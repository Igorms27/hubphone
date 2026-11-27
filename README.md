# Galaxy Desktop Hub (Portable)

Central gráfica portátil para controlar smartphones Samsung Galaxy (com suporte a **Modo Desktop / DeX via `--new-display`**) e qualquer dispositivo Android via **scrcpy** e **ADB**, com interfaces nativas para **Windows (WPF/PowerShell)** e **Linux (GTK4/Python)**.

---

## Principais Recursos

- **Modo Desktop (DeX / Virtual Display)** e **Espelhamento Direto** usando GPU (`opengl`), codec configurável (`h265`, `h264`, `av1`) e bitrate ajustável.
- **Detecção automática USB e Wi-Fi**:
  - Prioriza cabo USB (baixa latência) e descobre automaticamente o IP da rede sem fio pelo cabo.
  - **Pareamento por QR Code (sem cabo, Android 11+)** direto na tela do Hub, com descoberta e reconexão automática da porta via **mDNS** (`adb mdns services`).
  - Também suporta ativação clássica via cabo (`adb tcpip`), código manual de 6 dígitos (`adb pair`) e conexão direta por `IP:Porta`.
  - Identifica automaticamente o nome/modelo do aparelho, nível de bateria, carregamento (`⚡`) e estados `unauthorized` / `offline`.
- **Desbloqueio rápido**: acorda a tela, calcula o gesto de deslizar proporcional à resolução real (`wm size`) e envia opcionalmente o PIN configurado (oculto por padrão e salvo apenas no `config.json` local).
- **Preferências persistentes na interface (`⚙`)**:
  - Resolução/DPI do Modo Desktop (`1080p`, `1440p`, `900p`, `720p`)
  - Codec de vídeo, bitrate e driver de renderização
  - Alternar áudio, desligamento da tela física, mouse UHID com hover e limite de 60/120 FPS
- **Diagnóstico integrado** para Windows e Linux com leitura automática do `config.json`.

---

## Requisitos no Celular

1. Ative as **Opções do desenvolvedor** (*Configurações → Sobre o telefone → Informações do software → toque 7x em Número de compilação*).
2. Ative **Depuração USB** (e **Depuração por Wi-Fi** se quiser parear sem cabo no Android 11+).
3. Na primeira conexão com um computador, aceite o aviso **"Permitir depuração USB"** na tela do celular.

---

## Instalação e Uso

### Windows (10 / 11 — Portátil)

Os binários do `scrcpy` e `adb` não são versionados no Git. Para preparar a pasta portátil `bin/`:

1. Execute **`Baixar scrcpy (Windows).bat`** (ou `powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1`) para baixar automaticamente a versão oficial mais recente de `Genymobile/scrcpy` para `bin\`.
2. Inicie o hub dando dois cliques em **`Abrir - Samsung Galaxy A55.bat`** (ou `Samsung Galaxy A55.vbs`).
3. *(Opcional)* Execute **`Instalar Atalho na Area de Trabalho.bat`** para criar um atalho na Área de Trabalho.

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

Depois, execute:

```bash
./Abrir\ -\ Samsung\ Galaxy\ A55\ \(Linux\).sh
```

Para adicionar ao menu de aplicativos do sistema:

```bash
./Instalar\ Atalho\ no\ Menu\ \(Linux\).sh
```

---

## Configuração (`config.json`)

As preferências são salvas localmente em `config.json` (ignorado pelo `.gitignore` para nunca expor PIN ou IP local em commits). Se quiser criar manualmente antes de abrir o app, copie o modelo:

```bash
cp config.example.json config.json
```

Campos disponíveis em `config.example.json`:

| Chave | Padrão | Descrição |
| --- | --- | --- |
| `pin` | `""` | PIN/senha opcional da tela de bloqueio |
| `wifiIp` | `""` | IP local do aparelho (atualizado automaticamente via USB) |
| `wifiPort` | `5555` | Porta TCP/IP do ADB |
| `dexResolution` | `"1920x1080/192"` | Resolução e DPI do display virtual (`--new-display`) |
| `videoCodec` | `"h265"` | Codec de vídeo (`h265`, `h264`, `av1`) |
| `videoBitRate` | `"20M"` | Taxa de bits do vídeo (`8M`, `12M`, `20M`, `30M`) |
| `renderDriver` | `"opengl"` | Driver SDL (`opengl`, `auto`, `software`) |
| `turnScreenOff` | `true` | Apaga a tela física do aparelho ao iniciar |
| `enableAudio` | `true` | Transmite áudio do celular para o PC |
| `nativeMouse` | `false` | Usa mouse HID/UHID (`--mouse=uhid`) |
| `fps120` | `false` | Usa `--max-fps=120` (desmarcado usa `60` FPS) |

---

## Atalhos Úteis do `scrcpy`

- **`F11`** (ou **`Alt + F`**): alterna Tela Cheia.
- **`Alt + O`**: desliga a tela física mantendo o espelhamento ativo.
- **`Alt + Shift + O`**: religa a tela física.
- **`Alt + H`** / botão direito do mouse: voltar/Início conforme mapeamento padrão do scrcpy.

---

## Solução de Problemas

- **Linux:** execute `./Diagnostico_Conexao\ \(Linux\).sh`
- **Windows:** execute `Diagnostico_Conexao.bat`
- **QR Code fica em *"Pareando..."* no Linux (`firewalld`):** libere o mDNS (UDP 5353) na sua zona de rede com:
  ```bash
  sudo firewall-cmd --add-service=mdns --permanent && sudo firewall-cmd --reload
  ```
- **Pareou pelo QR Code, mas ainda aparece *Desconectado*:** desligue e ligue novamente a chave **Depuração por Wi-Fi** no celular para reenviar o anúncio mDNS e clique em `↻` no Hub.
- **Dispositivo aparece como `unauthorized`:** desbloqueie o aparelho e confirme a caixa *"Sempre permitir a partir deste computador"*.
- **Erro de codec no vídeo:** abra **⚙ Configurações** e troque `h265` para `h264`.

---

## Testes (Desenvolvimento)

```bash
python3 -m unittest discover -s tests -v
```

---

## Licenças e Créditos

- Os scripts e interfaces deste repositório são distribuídos sob a licença **MIT** (veja [LICENSE](LICENSE)).
- Este projeto integra e automatiza o **[scrcpy](https://github.com/Genymobile/scrcpy)** (licenciado sob **Apache License 2.0**, copyright Genymobile / Romain Vimont) e o **Android Debug Bridge (`adb`)**.
