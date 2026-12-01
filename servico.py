#!/usr/bin/env python3
"""
Serviço D-Bus "Monitor de recursos" — projeto acadêmico de Sistemas Operacionais.

O que este programa faz:
  1. Conecta ao session bus e pede o nome br.espinafre.a3.Monitor.
  2. Publica o objeto /br/espinafre/a3/Monitor com a interface br.espinafre.a3.Monitor.
  3. Oferece o MÉTODO ObterStatus(), que devolve CPU %, memória % e nº de processos.
  4. A cada 2 segundos mede a CPU e emite o SINAL AlertaCPU(uso) quando ela passa do limite.

O cliente que conversa com este serviço está no arquivo cliente.py.
"""

# =============================================================================
# COMO RODAR (no Linux, testado no Ubuntu 24.04, dentro da pasta do projeto)
# =============================================================================
#
# 0) Instalar os pacotes (só na primeira vez):
#
#      sudo apt update
#      sudo apt install -y python3-dbus python3-gi stress-ng
#
# 1) TERMINAL 1 — colocar o serviço no ar e deixar rodando:
#
#      python3 servico.py
#
#    Se o alerta não disparar na demonstração, use um limite menor (ex.: 50%):
#
#      python3 servico.py 50
#
#    Saída esperada:
#      Serviço br.espinafre.a3.Monitor no ar.
#      Objeto: /br/espinafre/a3/Monitor | Interface: br.espinafre.a3.Monitor
#      Limite de alerta: 80% (checagem a cada 2 s)
#      Aguardando chamadas... (Ctrl+C para encerrar)
#
# 2) TERMINAL 2 — testar o serviço só com as ferramentas do sistema:
#
#    O serviço aparece no session bus?
#      busctl --user list --no-pager | grep espinafre
#
#    O "cardápio" do serviço (introspecção):
#      busctl --user introspect br.espinafre.a3.Monitor /br/espinafre/a3/Monitor --no-pager
#
#    Chamar o método pelo terminal (resposta parecida com: ddu 3.5 41.2 231):
#      busctl --user call br.espinafre.a3.Monitor /br/espinafre/a3/Monitor br.espinafre.a3.Monitor ObterStatus
#
#    Escutar o sinal (depois rode o stress-ng num terceiro terminal):
#      busctl --user monitor br.espinafre.a3.Monitor
#
# 3) Depois, rode o cliente: veja os comandos no começo do arquivo cliente.py.
#
# Para encerrar: Ctrl+C
#
# Problemas comuns:
#   "No module named 'dbus'"     -> faça o passo 0 e use o python3 do sistema (fora de venv)
#   "o nome ... já está em uso"  -> o serviço já está rodando em outro terminal
#   o busctl abre uma tela e não volta -> é o paginador: aperte q
# =============================================================================

import os
import sys

import dbus
import dbus.exceptions
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

# ---------------------------------------------------------------------------
# Contrato do serviço (os mesmos nomes são usados no cliente.py)
# ---------------------------------------------------------------------------
NOME_SERVICO = "br.espinafre.a3.Monitor"     # nome conhecido no barramento
CAMINHO_OBJETO = "/br/espinafre/a3/Monitor"  # caminho do objeto
INTERFACE = "br.espinafre.a3.Monitor"        # interface (método + sinal)

INTERVALO_SEGUNDOS = 2
LIMITE_PADRAO = 80.0


def log(mensagem):
    """Imprime na hora (flush), para a saída aparecer em tempo real na demonstração."""
    print(mensagem, flush=True)


# ---------------------------------------------------------------------------
# Leitura de dados do kernel (/proc)
# Essas funções não usam D-Bus: só leem e interpretam arquivos do /proc.
# ---------------------------------------------------------------------------
def ler_arquivo(caminho):
    with open(caminho) as arquivo:
        return arquivo.read()


def tempos_cpu(texto_stat):
    """
    Recebe o conteúdo de /proc/stat e devolve (tempo_ocioso, tempo_total) da CPU.

    A primeira linha de /proc/stat soma todos os núcleos, por exemplo:
        cpu  4705 356 584 3699 23 23 0 0 0 0
    Os campos são: user nice system idle iowait irq softirq steal guest guest_nice.
    Os dois últimos (guest) já estão somados em user/nice, então usamos só os 8 primeiros.
    """
    campos = texto_stat.splitlines()[0].split()[1:9]
    valores = [int(campo) for campo in campos]
    ocioso = valores[3] + valores[4]  # idle + iowait
    total = sum(valores)
    return ocioso, total


def uso_cpu(amostra_anterior, amostra_atual):
    """Uso de CPU (%) entre duas amostras de tempos_cpu()."""
    ocioso_anterior, total_anterior = amostra_anterior
    ocioso_atual, total_atual = amostra_atual
    delta_total = total_atual - total_anterior
    if delta_total <= 0:
        return 0.0
    delta_ocioso = ocioso_atual - ocioso_anterior
    return 100.0 * (1.0 - delta_ocioso / delta_total)


def uso_memoria(texto_meminfo):
    """Recebe o conteúdo de /proc/meminfo e devolve o uso de memória RAM (%)."""
    valores = {}
    for linha in texto_meminfo.splitlines():
        partes = linha.split()
        if len(partes) >= 2:
            valores[partes[0].rstrip(":")] = int(partes[1])
    total = valores["MemTotal"]
    disponivel = valores["MemAvailable"]
    return 100.0 * (1.0 - disponivel / total)


def contar_processos(nomes_em_proc):
    """Cada pasta com nome numérico em /proc é o PID de um processo em execução."""
    return sum(1 for nome in nomes_em_proc if nome.isdigit())


# ---------------------------------------------------------------------------
# O objeto D-Bus
# ---------------------------------------------------------------------------
class Monitor(dbus.service.Object):
    """Tudo o que estiver marcado com @dbus.service... fica visível no barramento."""

    def __init__(self, conexao, limite):
        super().__init__(conexao, CAMINHO_OBJETO)  # publica o objeto no barramento
        self.limite = limite
        self.cpu = 0.0          # última medição de CPU (%)
        self.em_alerta = False  # True enquanto a CPU estiver acima do limite
        self.amostra_anterior = tempos_cpu(ler_arquivo("/proc/stat"))
        # Pede ao laço de eventos para chamar checar_cpu() a cada 2 segundos.
        GLib.timeout_add_seconds(INTERVALO_SEGUNDOS, self.checar_cpu)

    # MÉTODO: pergunta e resposta. "ddu" = double, double, inteiro sem sinal.
    # Teste no terminal:
    #   busctl --user call br.espinafre.a3.Monitor /br/espinafre/a3/Monitor br.espinafre.a3.Monitor ObterStatus
    @dbus.service.method(INTERFACE, in_signature="", out_signature="ddu")
    def ObterStatus(self):
        memoria = uso_memoria(ler_arquivo("/proc/meminfo"))
        processos = contar_processos(os.listdir("/proc"))
        log(f"[método] ObterStatus chamado -> CPU {self.cpu:.1f}% | "
            f"Memória {memoria:.1f}% | {processos} processos")
        return self.cpu, memoria, processos

    # SINAL: aviso de 1 para muitos. Ao chamar self.AlertaCPU(valor), o sinal é emitido.
    # Para escutar o sinal no terminal:
    #   busctl --user monitor br.espinafre.a3.Monitor
    @dbus.service.signal(INTERFACE, signature="d")
    def AlertaCPU(self, uso):
        log(f"[sinal]  AlertaCPU emitido (CPU {uso:.1f}%)")

    def checar_cpu(self):
        """Chamado pelo laço de eventos a cada 2 segundos."""
        amostra_atual = tempos_cpu(ler_arquivo("/proc/stat"))
        self.cpu = uso_cpu(self.amostra_anterior, amostra_atual)
        self.amostra_anterior = amostra_atual

        if self.cpu >= self.limite and not self.em_alerta:
            self.em_alerta = True
            self.AlertaCPU(self.cpu)  # emite o sinal uma única vez
        elif self.cpu < self.limite and self.em_alerta:
            self.em_alerta = False
            log(f"[info]   CPU voltou ao normal ({self.cpu:.1f}%)")

        return True  # True = continuar repetindo a cada 2 segundos


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------
def main():
    limite = float(sys.argv[1]) if len(sys.argv) > 1 else LIMITE_PADRAO

    # Liga o dbus-python ao laço de eventos da GLib (onde o programa fica esperando mensagens).
    DBusGMainLoop(set_as_default=True)

    # Conecta ao session bus pelo socket /run/user/<UID>/bus.
    conexao = dbus.SessionBus()

    # Pede o nome conhecido ao daemon (mensagem RequestName).
    try:
        nome = dbus.service.BusName(NOME_SERVICO, conexao, do_not_queue=True)
    except dbus.exceptions.NameExistsException:
        log(f"Erro: o nome {NOME_SERVICO} já está em uso. O serviço já está rodando em outro terminal?")
        sys.exit(1)

    monitor = Monitor(conexao, limite)  # noqa: F841 (precisa continuar existindo)

    log(f"Serviço {nome.get_name()} no ar.")
    log(f"Objeto: {CAMINHO_OBJETO} | Interface: {INTERFACE}")
    log(f"Limite de alerta: {limite:.0f}% (checagem a cada {INTERVALO_SEGUNDOS} s)")
    log("Aguardando chamadas... (Ctrl+C para encerrar)")

    try:
        GLib.MainLoop().run()  # fica aqui para sempre, esperando mensagens e o timer
    except KeyboardInterrupt:
        log("\nServiço encerrado.")


if __name__ == "__main__":
    main()
