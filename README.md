# HubPhone

[![CI](https://github.com/Igorms27/hubphone/actions/workflows/ci.yml/badge.svg)](https://github.com/Igorms27/hubphone/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Espelhamento rápido de tela **Android** para **Windows** e **Linux** via cabo USB ou Wi-Fi — em um **único executável 100% offline**, já com `scrcpy` e `adb` embutidos.

---

## Download e Uso (1 clique)

Acesse a página de [**Releases**](https://github.com/Igorms27/hubphone/releases/latest) e baixe apenas o arquivo do seu sistema:

- **Windows:** baixe **`HubPhone.exe`** e dê dois cliques.
- **Linux:** baixe **`HubPhone-linux`**, dê permissão de execução (`chmod +x HubPhone-linux`) e execute.

Não precisa extrair `.zip`, rodar `.bat`, nem instalar `scrcpy`, `adb` ou Python.

---

## Recursos

- **Espelhamento rápido em 1 clique** via cabo USB (baixa latência) ou Wi-Fi.
- **Pareamento Wi-Fi sem cabo por QR Code** (Android 11+), com descoberta automática via mDNS e fixação em TCP/IP (`5555`).
- **Status em tempo real**: nome do aparelho, bateria, indicador de carregamento (`⚡`) e detecção de autorização USB.
- **Desbloqueio rápido**: acorda a tela e envia opcionalmente o PIN (salvo apenas localmente).
- **Opções rápidas**: apagar tela física, áudio do celular no PC, mouse nativo (`uhid`), modo 60/120 FPS, codec (`H265`, `H264`, `AV1`) e bitrate.

---

## Requisitos no Celular

1. Ative as **Opções do desenvolvedor** (*Configurações → Sobre o telefone → Informações do software → toque 7x em Número de compilação*).
2. Ative **Depuração USB** (e **Depuração por Wi-Fi** para parear sem cabo via QR Code).
3. Na primeira conexão, toque em **"Permitir depuração USB"** na tela do celular.

---

## Desenvolvimento e Build Local

```bash
# Instalar dependências (Python 3.10–3.13)
pip install -e ".[build]"

# Executar em modo desenvolvimento
python main.py

# Rodar testes
python -m unittest discover -s tests -v

# Gerar executável único offline (baixa o scrcpy oficial automaticamente)
python build.py

# No Linux, opcionalmente embutir o scrcpy/adb já instalados no sistema:
python build.py --use-system-tools
```

Para publicar uma nova release automática no GitHub com `HubPhone.exe` e `HubPhone-linux`:

```bash
git tag v2.0.0
git push origin v2.0.0
```

---

## Licenças

- Código sob licença **MIT** ([LICENSE](LICENSE)).
- Empacota **[scrcpy](https://github.com/Genymobile/scrcpy)** (Apache 2.0) e **Android Debug Bridge (`adb`)**.
