#!/usr/bin/env python3
"""
Cliente D-Bus do "Monitor de recursos" — projeto acadêmico de Sistemas Operacionais.

O que este programa faz:
  1. Conecta ao session bus e encontra o serviço br.espinafre.a3.Monitor.
  2. Chama o MÉTODO ObterStatus() e mostra a resposta.
  3. Se inscreve no SINAL AlertaCPU e, a cada alerta recebido, reage:
     mostra o aviso e chama ObterStatus() de novo para exibir a situação atual.

O serviço que este cliente usa está no arquivo servico.py.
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
# 1) TERMINAL 1 — o serviço precisa estar rodando ANTES do cliente:
#
#      python3 servico.py
#
# 2) TERMINAL 2 — ver as mensagens passando pelo barramento (demonstração):
#
#      dbus-monitor --session "sender='br.espinafre.a3.Monitor'" "destination='br.espinafre.a3.Monitor'"
#
# 3) TERMINAL 3 — rodar o cliente:
#
#      python3 cliente.py
#
#    Saída esperada:
#      Status: CPU 2.1% | Memória 41.0% | 230 processos
#      Ouvindo alertas... (Ctrl+C para encerrar)
#
# 4) TERMINAL 4 — ocupar a CPU por 15 segundos para disparar o sinal:
#
#      stress-ng --cpu 0 --timeout 15s
#
#    (numa VM do VirtualBox sobre o Hyper-V, use: stress-ng --x86cpuid 0 --timeout 15s)
#
#    O que deve aparecer:
#      Terminal 1 (serviço): [sinal]  AlertaCPU emitido (CPU 9x.x%)
#      Terminal 2 (monitor): method call ObterStatus, method return, signal AlertaCPU
#      Terminal 3 (cliente): >>> ALERTA RECEBIDO: CPU em 9x.x%  e o status de novo
#
# Para encerrar qualquer terminal: Ctrl+C
#
# Problemas comuns:
#   "Serviço ... não encontrado"   -> rode o servico.py (passo 1) antes do cliente
#   "No module named 'dbus'"       -> faça o passo 0 e use o python3 do sistema (fora de venv)
#   "stress-ng: command not found" -> faça o passo 0
#   o alerta não dispara           -> rode o serviço com limite menor: python3 servico.py 50
# =============================================================================

import sys

import dbus
import dbus.exceptions
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

# Mesmos nomes do servico.py
NOME_SERVICO = "br.espinafre.a3.Monitor"
CAMINHO_OBJETO = "/br/espinafre/a3/Monitor"
INTERFACE = "br.espinafre.a3.Monitor"


def log(mensagem):
    print(mensagem, flush=True)


def mostrar_status(monitor):
    """Chama o método remoto ObterStatus() e imprime a resposta."""
    try:
        cpu, memoria, processos = monitor.ObterStatus()  # method call -> espera o method return
    except dbus.exceptions.DBusException as erro:
        log(f"Erro ao chamar ObterStatus: {erro.get_dbus_name()}")
        return
    log(f"Status: CPU {cpu:.1f}% | Memória {memoria:.1f}% | {processos} processos")


def main():
    # Liga o dbus-python ao laço de eventos da GLib (necessário para receber sinais).
    DBusGMainLoop(set_as_default=True)

    conexao = dbus.SessionBus()

    # Pergunta ao daemon se alguém tem o nome br.espinafre.a3.Monitor (método NameHasOwner).
    if not conexao.name_has_owner(NOME_SERVICO):
        log(f"Serviço {NOME_SERVICO} não encontrado.")
        log("Rode primeiro, em outro terminal: python3 servico.py")
        sys.exit(1)

    # Cria um "procurador" (proxy) para o objeto remoto. Chamar um método nele
    # vira uma mensagem D-Bus. follow_name_owner_changes=True mantém o cliente
    # funcionando mesmo se o serviço for reiniciado.
    objeto = conexao.get_object(NOME_SERVICO, CAMINHO_OBJETO, follow_name_owner_changes=True)
    monitor = dbus.Interface(objeto, dbus_interface=INTERFACE)

    # 1) Chamada de método
    mostrar_status(monitor)

    # 2) Inscrição no sinal: o daemon passa a nos entregar todo AlertaCPU desse serviço.
    def ao_receber_alerta(uso):
        log(f">>> ALERTA RECEBIDO: CPU em {uso:.1f}%")
        mostrar_status(monitor)  # reação ao sinal: pede o status atualizado

    conexao.add_signal_receiver(
        ao_receber_alerta,
        signal_name="AlertaCPU",
        dbus_interface=INTERFACE,
        bus_name=NOME_SERVICO,
        path=CAMINHO_OBJETO,
    )

    log("Ouvindo alertas... (Ctrl+C para encerrar)")

    try:
        GLib.MainLoop().run()  # fica esperando sinais chegarem
    except KeyboardInterrupt:
        log("\nCliente encerrado.")


if __name__ == "__main__":
    main()
