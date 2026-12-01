#!/bin/bash
# Demonstracao automatica do monitor de CPU com D-Bus.
# Precisa de: tmux, stress-ng, python3-dbus e python3-gi.
#
# Monta 4 paineis no tmux e digita sozinho, em ordem, os comandos da demonstracao:
#   1 SERVICO  (cima, esquerda):  python3 servico.py LIMITE
#   2 MONITOR  (cima, direita):   dbus-monitor ... (mostra as mensagens no barramento)
#   4 CARGA    (baixo, direita):  busctl --user introspect ... (o "cardapio" do servico)
#   3 CLIENTE  (baixo, esquerda): python3 cliente.py   (chama o metodo e espera o sinal)
#   4 CARGA    (baixo, direita):  stress-ng ...        (sobe a CPU para disparar o sinal)
#
# Uso (FORA do tmux, dentro da pasta do projeto):
#   bash demo.sh            -> alerta quando a CPU passar de 50%; carga em todos os nucleos
#   bash demo.sh 30         -> mesmo, mas com o alerta em 30%
#   bash demo.sh 50 1       -> alerta em 50%, carga em 1 nucleo so
#
# Por que "stress-ng --x86cpuid" e nao "stress-ng --cpu"?
#   Os dois deixam a CPU em 100% de verdade. Mas quando o VirtualBox roda por
#   cima do Hyper-V (Windows com Integridade da memoria ligada), com o "--cpu" a VM congela e
#   o Linux nem enxerga o uso. A instrucao CPUID obriga a CPU virtual a devolver o
#   controle ao VirtualBox a cada execucao; assim os relogios da VM seguem andando,
#   a tela nao trava e o /proc/stat mede a carga certa.
#
# Para sair: Ctrl+C em cada painel, depois Ctrl+B e D, e por fim:  tmux kill-server

LIMITE="${1:-50}"
NUCLEOS="${2:-0}"   # 0 = um trabalhador por nucleo
PASTA="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PASTA" || exit 1

if [ -n "$TMUX" ]; then
  echo "Rode fora do tmux: aperte Ctrl+B e depois D, e rode de novo."
  exit 1
fi

# limpa restos de execucoes anteriores
tmux kill-server 2>/dev/null
pkill -f "python3 servico.py" 2>/dev/null
pkill -f "python3 cliente.py" 2>/dev/null
pkill -x dbus-monitor 2>/dev/null
sleep 1

tmux new-session -d -s demo -c "$PASTA"
tmux split-window -h -t demo -c "$PASTA"
tmux split-window -v -t demo:0.0 -c "$PASTA"
tmux split-window -v -t demo:0.2 -c "$PASTA"
tmux set -g pane-border-status top
tmux set -g pane-border-format ' #{pane_title} '
tmux select-pane -t demo:0.0 -T '1 - SERVICO (servico.py)'
tmux select-pane -t demo:0.2 -T '2 - MONITOR DO BARRAMENTO (dbus-monitor)'
tmux select-pane -t demo:0.1 -T '3 - CLIENTE (cliente.py)'
tmux select-pane -t demo:0.3 -T '4 - CARGA DE CPU (stress-ng)'
tmux select-pane -t demo:0.0

MONITOR="dbus-monitor --session \"sender='br.espinafre.a3.Monitor'\" \"destination='br.espinafre.a3.Monitor'\""
INTROSPECT="busctl --user introspect --no-pager br.espinafre.a3.Monitor /br/espinafre/a3/Monitor br.espinafre.a3.Monitor"

(
  sleep 4
  tmux select-pane -t demo:0.0; tmux send-keys -t demo:0.0 "python3 servico.py $LIMITE" Enter
  sleep 5
  tmux select-pane -t demo:0.2; tmux send-keys -t demo:0.2 "$MONITOR" Enter
  sleep 5
  tmux select-pane -t demo:0.3; tmux send-keys -t demo:0.3 "$INTROSPECT" Enter
  sleep 7
  tmux select-pane -t demo:0.1; tmux send-keys -t demo:0.1 "python3 cliente.py" Enter
  sleep 8
  tmux select-pane -t demo:0.3; tmux send-keys -t demo:0.3 "stress-ng --x86cpuid $NUCLEOS --timeout 15s" Enter
) >/dev/null 2>&1 &

tmux attach -t demo
