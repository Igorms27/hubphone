# HubPhone

[![CI](https://github.com/Igorms27/hubphone/actions/workflows/ci.yml/badge.svg)](https://github.com/Igorms27/hubphone/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Espelhamento rápido de tela **Android** via **cabo USB** para **Windows** e **Linux** — em um **único executável 100% offline**, já com `scrcpy` e `adb` embutidos.

---

## Download e Uso

Baixe o executável do seu sistema na página de [**Releases**](https://github.com/Igorms27/hubphone/releases/latest):

- **Windows:** baixe **`HubPhone.exe`** e dê dois cliques.
- **Linux:** baixe **`HubPhone-linux`**, dê permissão (`chmod +x HubPhone-linux`) e execute.

Plugue o cabo USB no celular — o HubPhone detecta automaticamente — e clique em **Espelhar Tela**.

---

## Como funciona

- **Detecção USB automática:** mostra modelo e bateria assim que o cabo é conectado.
- **Configuração fixa otimizada:** H.264 a 20 Mbps / 60 FPS com latência mínima, áudio do celular no PC e tela física apagada automaticamente ao espelhar.
- **Desbloqueio automático (opcional):** salve seu PIN em **⚙** (armazenado apenas localmente) para desbloquear a tela ao clicar em **Espelhar Tela**.

---

## Build Local

```bash
pip install -e ".[build]"
python -m unittest discover -s tests -v
python build.py
```

---

## Licenças

- Código sob licença **MIT** ([LICENSE](LICENSE)).
- Empacota **[scrcpy](https://github.com/Genymobile/scrcpy)** (Apache 2.0) e **Android Debug Bridge (`adb`)**.
