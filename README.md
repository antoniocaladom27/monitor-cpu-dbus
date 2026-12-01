# Monitor de CPU com D-Bus

Um serviço para Linux que mede o uso da CPU e conversa com outros programas pelo **D-Bus**, o barramento de mensagens do Linux. Ele oferece um **método** para consultar o status do sistema e emite um **sinal** de alerta quando a CPU passa do limite. O cliente chama o método, se inscreve no sinal e reage a cada alerta, sem nunca falar direto com o serviço: tudo passa pelo barramento.

![Demonstração em 4 painéis: serviço, monitor do barramento, cliente e carga de CPU](docs/demo-alerta.gif)

*Os 4 painéis da demonstração. Quando o `stress-ng` leva a CPU a cerca de 98%, o serviço emite o alerta, o monitor mostra o sinal passando pelo barramento e o cliente recebe o aviso. O vídeo completo (68 s) está em [`docs/video-demo.webm`](docs/video-demo.webm).*

## O que o projeto mostra

- A diferença entre o **system bus** (um por computador, com os serviços do sistema) e o **session bus** (um por usuário logado). O serviço roda no session bus, sem precisar de root.
- Como um programa **registra um nome** no barramento e publica um **objeto** com uma **interface**.
- A diferença entre **método** (pergunta com resposta, de um programa para outro) e **sinal** (aviso sem destinatário, entregue a quem se inscreveu).
- A **introspecção** de serviços reais do Linux, o NetworkManager e o UPower, com o `busctl`.
- As mensagens passando pelo barramento, vistas ao vivo com o `dbus-monitor`.

## Como funciona

| Elemento | Valor |
|---|---|
| Nome no barramento | `br.espinafre.a3.Monitor` (session bus) |
| Objeto | `/br/espinafre/a3/Monitor` |
| Interface | `br.espinafre.a3.Monitor` |
| Método | `ObterStatus() → ddu`: uso de CPU (%), uso de memória (%) e número de processos |
| Sinal | `AlertaCPU(d)`: o uso de CPU no momento em que passou do limite |

- **`servico.py`** registra o nome e publica o objeto. A cada 2 segundos mede a CPU lendo o `/proc/stat`. O método `ObterStatus` lê também o `/proc/meminfo` e conta os processos em `/proc`. Quando a CPU chega ao limite (80% por padrão, ou o valor passado na linha de comando), emite o sinal `AlertaCPU` **uma vez por pico** e só volta a avisar depois que a CPU baixa.
- **`cliente.py`** confere se o serviço está no ar, chama `ObterStatus`, se inscreve no sinal `AlertaCPU` e, a cada alerta recebido, chama o método de novo para mostrar o estado atualizado.
- **`demo.sh`** é um script em Bash que divide o terminal em 4 painéis com o `tmux` e digita os comandos de cada um, na ordem certa, para a demonstração sair igual toda vez.

![Os 4 painéis se ligam pelo D-Bus; ninguém fala direto com ninguém](docs/arquitetura-4-paineis.png)

<details>
<summary>Fluxograma da demonstração, do comando ao alerta</summary>

![Fluxograma da demonstração](docs/fluxograma.png)

</details>

### O que passa pelo barramento

Trecho do `dbus-monitor` durante a demonstração (linhas resumidas):

```text
method call    sender=:1.126 -> destination=br.espinafre.a3.Monitor serial=4 member=ObterStatus
method return  sender=:1.123 -> destination=:1.126 serial=5 reply_serial=4
   double 1.03093
   double 31.7514
   uint32 203
signal         sender=:1.123 -> destination=(null destination) serial=6 member=AlertaCPU
   double 98.1818
```

- `:1.123` é o serviço e `:1.126` é o cliente: são os nomes únicos que o barramento dá a cada conexão.
- A resposta traz `reply_serial=4`, o número da pergunta a que ela responde.
- O sinal sai com `(null destination)`: o serviço só avisa, e o barramento entrega a quem se inscreveu.

## Como rodar

Testado no Ubuntu 24.04 (é preciso uma sessão gráfica, que é onde existe o session bus).

```bash
sudo apt update
sudo apt install -y python3-dbus python3-gi tmux stress-ng

git clone https://github.com/antoniocaladom27/monitor-cpu-dbus.git
cd monitor-cpu-dbus
bash demo.sh
```

A demonstração roda sozinha em cerca de 1 minuto. Opções:

```bash
bash demo.sh        # alerta quando a CPU passar de 50%, carga em todos os núcleos
bash demo.sh 30     # alerta em 30%
bash demo.sh 50 1   # alerta em 50%, carga em um núcleo só
```

Para sair: `Ctrl+B` e depois `D`, e por fim `tmux kill-server`.

### Sem o script, em 4 terminais

```bash
python3 servico.py 50                       # terminal 1: o serviço
dbus-monitor --session "sender='br.espinafre.a3.Monitor'" "destination='br.espinafre.a3.Monitor'"   # terminal 2
python3 cliente.py                          # terminal 3: o cliente
stress-ng --cpu 0 --timeout 15s             # terminal 4: a carga
```

O serviço também pode ser testado só com as ferramentas do sistema:

```bash
busctl --user introspect br.espinafre.a3.Monitor /br/espinafre/a3/Monitor br.espinafre.a3.Monitor --no-pager
busctl --user call br.espinafre.a3.Monitor /br/espinafre/a3/Monitor br.espinafre.a3.Monitor ObterStatus
```

## Inspecionando serviços reais do Linux

Antes do serviço próprio, o projeto inspecionou dois serviços do system bus: o **NetworkManager** (rede) e o **UPower** (energia).

```bash
busctl list --no-pager | grep -E "UPower|NetworkManager"
busctl tree org.freedesktop.NetworkManager --no-pager
busctl introspect org.freedesktop.NetworkManager /org/freedesktop/NetworkManager org.freedesktop.NetworkManager --no-pager
busctl get-property org.freedesktop.NetworkManager /org/freedesktop/NetworkManager org.freedesktop.NetworkManager State
upower -i /org/freedesktop/UPower/devices/battery_BAT0
busctl get-property org.freedesktop.UPower /org/freedesktop/UPower/devices/battery_BAT0 org.freedesktop.UPower.Device Percentage
```

| `busctl list` no system bus | Introspecção do NetworkManager | Bateria pelo UPower |
|---|---|---|
| ![busctl list](docs/system-bus-busctl-list.jpg) | ![busctl introspect NetworkManager](docs/networkmanager-introspect.jpg) | ![UPower bateria](docs/upower-bateria.png) |

## Um problema no caminho: a VM congelava com o stress-ng

A demonstração roda numa VM do VirtualBox num notebook com Windows 11. Como a "Integridade da memória" do Windows estava ligada, o VirtualBox rodava por cima do Hyper-V. Nessa situação, o `stress-ng --cpu` congelava a VM inteira, e com carga parcial o Linux contava o tempo ocupado como ocioso: o `vmstat` mostrava de 89% a 95% de CPU livre e o alerta nunca disparava.

A solução foi trocar a carga por `stress-ng --x86cpuid`. A CPU também fica em 100% de verdade, mas a instrução CPUID devolve o controle ao VirtualBox a cada execução. Assim os relógios da VM seguem andando, a tela não trava e o `/proc/stat` mede a carga certa. O `demo.sh` já usa essa opção; em Linux rodando direto no computador, `--cpu` também funciona.

## Estrutura

```text
servico.py   o serviço D-Bus (método ObterStatus e sinal AlertaCPU)
cliente.py   o cliente (chama o método e reage ao sinal)
demo.sh      a demonstração automática em 4 painéis (tmux)
docs/        GIF, vídeo, diagramas e prints da execução
```

## Contexto

Projeto em grupo da disciplina Organização de Computadores e Sistemas Operacionais, do curso de Engenharia de Software da Unifacs (2026.2). Tema: comunicação entre aplicações Linux com D-Bus.

**Tecnologias:** Python 3, dbus-python, GLib, D-Bus (`busctl`, `dbus-monitor`), Bash, tmux, stress-ng, Ubuntu 24.04 no VirtualBox.
