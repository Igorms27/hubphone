# HubPhone

[![CI](https://github.com/Igorms27/hubphone/actions/workflows/ci.yml/badge.svg)](https://github.com/Igorms27/hubphone/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Linux%20(GTK4)%20%7C%20Windows%20(WPF)-059669.svg)](#instalação-e-uso)

Central gráfica portátil para controlar smartphones **Samsung Galaxy** (com suporte a **Modo Desktop / DeX** via display virtual) e qualquer dispositivo **Android** usando **scrcpy** e **ADB**, com interfaces nativas para **Linux (GTK4 / Python)** e **Windows (WPF / PowerShell)** — zero dependências externas via `pip`.

<p align="center">
  <img src="assets/screenshot-main.png" alt="Tela Principal do HubPhone" width="380"/>
  &nbsp;&nbsp;&nbsp;
  <img src="assets/screenshot-qr.png" alt="Pareamento por QR Code no HubPhone" width="395"/>
</p>

---

## Principais Recursos

- **Modo Desktop (DeX / Virtual Display)** e **Espelhamento Direto** com renderização na GPU (`opengl`), codec configurável (`h265`, `h264`, `av1`) e bitrate ajustável.
- **Pareamento sem cabo por QR Code (Android 11+)**:
  - Codificador QR Code próprio embutido (zero dependências externas).
  - Descoberta automática via **mDNS** (`adb mdns services`) e **promoção automática para TCP/IP fixo (`5555`)**, mantendo a conexão estável mesmo quando a tela física apaga (`--turn-screen-off`).
  - Suporte adicional a ativação via cabo USB, código manual de 6 dígitos (`adb pair`) e conexão direta por `IP:Porta`.
- **Status inteligente em tempo real**: exibe nome/modelo do aparelho, porcentagem de bateria, indicador de carregamento (`⚡`) e diferencia estados `unauthorized` / `offline` (além de alertar caso o `firewalld` bloqueie mDNS no Linux).
- **Desbloqueio rápido e seguro**: acorda a tela, calcula o gesto de deslizar proporcional à resolução real (`wm size`) e envia opcionalmente o PIN (mascarado na interface e salvo apenas localmente com permissão `0600`).
- **Preferências persistentes (`⚙`)**: resolução DeX (`1080p`, `1440p`, `900p`, `720p`), codec, bitrate, driver SDL, áudio, desligamento da tela física, mouse UHID com hover e modo 60/120 FPS.

---

## Requisitos no Celular

> **Dica:** dentro do próprio app, basta clicar no botão **`?`** no canto superior direito para ver este passo a passo a qualquer momento.

1. Ative as **Opções do desenvolvedor** (*Configurações → Sobre o telefone → Informações do software → toque 7x em Número de compilação*).
2. Ative **Depuração USB** (e **Depuração por Wi-Fi** para parear sem cabo via QR Code).
3. Na primeira conexão com um computador, aceite o aviso **"Permitir depuração USB"** na tela do celular.

---

## Instalação e Uso

### Linux (Arch, Ubuntu/Debian, Fedora, openSUSE)

Instale o `scrcpy`, `adb` e as bibliotecas GTK4 / PyGObject da sua distribuição:

- **Arch Linux / Manjaro / EndeavourOS:**
  ```bash
  sudo pacman -S scrcpy android-tools android-udev python-gobject gtk4
  ```
- **Ubuntu / Debian / Pop!_OS / Linux Mint:**
  ```bash
  sudo apt update && sudo apt install scrcpy adb python3-gi gir1.2-gtk-4.0
  ```
- **Fedora:**
  ```bash
  sudo dnf install android-tools python3-gobject gtk4
  # Instale também o scrcpy via RPM Fusion ou COPR (ex.: zeno/scrcpy)
  ```
- **openSUSE:**
  ```bash
  sudo zypper install scrcpy android-tools python3-gobject gtk4
  ```

Clone o repositório e inicie o **HubPhone**:

```bash
git clone https://github.com/Igorms27/hubphone.git
cd hubphone
./"Abrir HubPhone (Linux).sh"
```

Para adicionar o atalho ao menu de aplicativos do sistema:

```bash
./"Instalar Atalho no Menu (Linux).sh"
```

### Windows (10 / 11 — Portátil)

- **Opção A — Pacote já pronto (Recomendado para iniciantes):**
  1. Baixe o arquivo **`HubPhone-Portable.zip`** na página de [**Releases**](https://github.com/Igorms27/hubphone/releases/latest) e extraia em qualquer pasta.
  2. Dê dois cliques em **`Abrir HubPhone.bat`** (ele já vem com tudo pronto, sem precisar instalar nada).
- **Opção B — Clonando ou baixando o código-fonte:**
  1. Dê dois cliques em **`Abrir HubPhone.bat`**: na primeira abertura, o próprio Hub pergunta se você quer baixar o `scrcpy` automaticamente com 1 clique (ou rode `Baixar scrcpy (Windows).bat`).
- *(Opcional)* Execute **`Instalar Atalho na Area de Trabalho.bat`** para criar o atalho na Área de Trabalho.
- **Nota sobre o Windows SmartScreen:** se o Windows exibir a tela azul *"O Windows protegeu o computador"* na primeira abertura, clique em **Mais informações → Executar assim mesmo** (comportamento padrão do Windows para scripts gratuitos sem assinatura comercial).

---

## Configuração (`config.json`)

As preferências pessoais ficam somente no arquivo local `config.json` (ignorado pelo `.gitignore`). Para criar manualmente a partir do modelo:

```bash
cp config.example.json config.json
```

| Chave | Padrão | Descrição |
| --- | --- | --- |
| `pin` | `""` | PIN/senha opcional da tela de bloqueio |
| `wifiIp` | `""` | IP local do aparelho (preenchido automaticamente via QR / USB) |
| `wifiPort` | `5555` | Porta TCP/IP do ADB |
| `dexResolution` | `"1920x1080/192"` | Resolução e DPI do display virtual (`--new-display`) |
| `videoCodec` | `"h265"` | Codec de vídeo (`h265`, `h264`, `av1`) |
| `videoBitRate` | `"20M"` | Taxa de bits do vídeo (`8M`, `12M`, `20M`, `30M`) |
| `renderDriver` | `"opengl"` | Driver SDL (`opengl`, `auto`, `software`) |
| `turnScreenOff` | `true` | Apaga a tela física do aparelho ao iniciar |
| `enableAudio` | `true` | Transmite áudio do celular para o PC |
| `nativeMouse` | `false` | Usa mouse HID/UHID (`--mouse=uhid`, solte com `Alt`) |
| `fps120` | `false` | Usa `--max-fps=120` (desmarcado usa `60` FPS) |

---

## Solução de Problemas

- **Linux:** execute `./"Diagnostico_Conexao (Linux).sh"`
- **Windows:** execute `Diagnostico_Conexao.bat`
- **QR Code fica em *"Pareando..."* no Linux (`firewalld`):** libere o mDNS (UDP 5353) na sua zona ativa:
  ```bash
  sudo firewall-cmd --add-service=mdns --permanent && sudo firewall-cmd --reload
  ```
- **Pareou pelo QR Code, mas ainda aparece *Desconectado*:** desligue e ligue novamente a chave **Depuração por Wi-Fi** no celular e clique em `↻` no Hub.
- **Dispositivo aparece como `unauthorized`:** desbloqueie o aparelho e confirme *"Sempre permitir a partir deste computador"*.
- **Erro de codec no vídeo:** abra **⚙ Configurações** e troque `h265` para `h264`.

---

## Testes Automatizados

```bash
python3 -m unittest discover -s tests -v
```

---

## Licenças e Créditos

- Código e interfaces deste repositório sob licença **MIT** ([LICENSE](LICENSE)).
- Integra o **[scrcpy](https://github.com/Genymobile/scrcpy)** (**Apache License 2.0**, copyright Genymobile / Romain Vimont) e o **Android Debug Bridge (`adb`)**.
