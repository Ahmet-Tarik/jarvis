# JARVIS

A macOS menu bar assistant for chat, reminders, and approval-gated actions.

![Platform macOS](https://img.shields.io/badge/Platform-macOS-24292f) ![Language Swift](https://img.shields.io/badge/Language-Swift-F05138) ![Language Python](https://img.shields.io/badge/Language-Python-3776AB) ![Language TypeScript](https://img.shields.io/badge/Language-TypeScript-3178C6) ![License MIT](https://img.shields.io/badge/License-MIT-green)

## Features

- 💬 Chat and view assistant activity from the macOS menu bar.
- ⏰ Create and manage reminders and follow-ups.
- 🧠 Save facts and decisions to verified workspace memory.
- ✉️ Browse recent IMAP messages and read them without marking them as read.
- 📱 Receive commands through a configured Telegram bot.
- 🎙️ Use push-to-talk and optional local speech tools.

## How it works

```mermaid
flowchart LR
  A["Swift menu bar and WebKit dashboard"] <-->|Chat and approvals| G["OpenClaw Gateway"]
  T["Telegram bot"] <-->|Direct messages| G
  G <-->|Tools and routing| P["JARVIS Core plugin"]
  P <-->|Tool calls and results| B["Python bridges"]
  B <-->|Read-only IMAP| M["Mailbox"]
  H["Python dashboard builder"] -->|Local JSON| A
```

The Swift app hosts the WebKit dashboard and sends chat requests to the OpenClaw Gateway. The gateway handles Telegram messages and calls the JARVIS Core plugin for routing and tools. Python bridges supply follow-up and mailbox data, and a separate Python builder writes the dashboard’s local state.

## Security & privacy

- The plugin requests explicit, one-time approval for external actions covered by its tool policy. An approval request expires after five minutes.
- The workspace write policy resolves paths with `realpath` before checking containment, including paths under symlinked directories.
- The [Telegram example](openclaw/telegram-channel.example.json) allows direct messages from one configured user and disables groups and configuration writes. The plugin also checks the configured owner ID before routing Telegram direct messages.
- Mail access opens the inbox read-only and fetches message bodies without marking them as read. The mail password comes from the gateway environment.

## Getting started

You need macOS, the Xcode command-line tools, and Python 3.11+. From the source root:

```sh
python3 -m venv .venv
.venv/bin/python hud/build.py
sh app/build.sh
open "$HOME/Applications/JARVIS.app"
```

Rebuild if you move the source directory. Chat and tools require a running OpenClaw Gateway and a configured model. Add the absolute path of `openclaw/plugins/jarvis-core` to `plugins.load.paths`, adapt the examples below, then restart the gateway and verify the plugin loaded. Set `JARVIS_OPENCLAW` in the app’s launch environment if your OpenClaw executable is installed elsewhere.

| Optional integration | Local OpenClaw setup |
| --- | --- |
| [Plugin and IMAP example](openclaw/jarvis-core-entry.example.json) | Use under `plugins.entries.jarvis-core`. Set the host and user, and supply `JARVIS_IMAP_PASSWORD` to the gateway environment. Omit `config.mail` to skip email. |
| [Telegram example](openclaw/telegram-channel.example.json) | Use under `channels.telegram`. Point `tokenFile` to a private local file and replace the allowed user ID before enabling the channel. Set `TELEGRAM_CHAT_ID` to the owner’s numeric ID in the private `~/.config/job-search/telegram.env` file so the plugin can verify the sender. |

Voice and job-search integrations need their own local dependencies and configuration. Run the TypeScript tests with Node.js 22.18+:

```sh
node --test openclaw/plugins/jarvis-core/*.test.ts
```

## Tech stack

| Layer | Technology |
| --- | --- |
| macOS interface | Swift, AppKit, WebKit |
| Tool routing and policy | OpenClaw, TypeScript |
| Dashboard and bridges | Python, HTML, JavaScript |
| Integrations | Telegram, IMAP |

OpenJarvis components carry a [separate license](third_party/openjarvis/LICENSE).

<details>
<summary>🇹🇷 Türkçe</summary>

JARVIS, sohbet, hatırlatıcı ve onaylı işlemleri macOS menü çubuğuna getirir.

### Özellikler

- 💬 Menü çubuğundan sohbet edin ve asistanın durumunu görün.
- ⏰ Hatırlatıcı ve takip konuları oluşturup yönetin.
- 🧠 Bilgileri ve kararları doğrulamalı çalışma alanı belleğine yazın.
- ✉️ Son IMAP iletilerini listeleyin ve okundu olarak işaretlemeden okuyun.
- 📱 Yapılandırılmış Telegram botundan komut verin.
- 🎙️ Bas-konuş ve isteğe bağlı yerel ses araçlarını kullanın.

### Nasıl çalışır?

```mermaid
flowchart LR
  A["Swift menü çubuğu ve WebKit paneli"] <-->|Sohbet ve onay| G["OpenClaw Gateway"]
  T["Telegram botu"] <-->|Özel mesajlar| G
  G <-->|Araçlar ve yönlendirme| P["JARVIS Core eklentisi"]
  P <-->|Çağrılar ve sonuçlar| B["Python köprüleri"]
  B <-->|Salt okunur IMAP| M["Posta kutusu"]
  H["Python panel üreticisi"] -->|Yerel JSON| A
```

Swift uygulaması WebKit panelini gösterir ve sohbet isteklerini OpenClaw Gateway’e gönderir. Gateway, Telegram iletilerini alır ve araçlar ile yönlendirme için JARVIS Core eklentisini çağırır. Python köprüleri takip ve posta verisini sağlar. Ayrı bir Python betiği panelin yerel durumunu üretir.

### Güvenlik ve gizlilik

- Araç politikasının kapsadığı harici işlemler açık, tek seferlik onay ister. İstek beş dakika sonra sona erer.
- Çalışma alanı yazma politikası, sembolik bağlantılar dahil yolları `realpath` ile çözüp sınırları denetler.
- [Telegram örneği](openclaw/telegram-channel.example.json) yalnızca yapılandırılan kullanıcının özel mesajlarına izin verir. Gruplar ve yapılandırma yazma kapalıdır. Eklenti, Telegram özel mesajlarını yönlendirmeden önce yapılandırılan sahip kimliğini de denetler.
- Posta kutusu salt okunur açılır. İletiler okundu olarak işaretlenmez ve parola Gateway ortamından alınır.

### Kurulum

macOS, Xcode komut satırı araçları ve Python 3.11+ gerekir. Kaynak kökünde çalıştırın:

```sh
python3 -m venv .venv
.venv/bin/python hud/build.py
sh app/build.sh
open "$HOME/Applications/JARVIS.app"
```

Kaynak klasörünü taşırsanız yeniden derleyin. Sohbet ve araçlar için çalışan bir OpenClaw Gateway ve yapılandırılmış bir model gerekir. `openclaw/plugins/jarvis-core` klasörünün mutlak yolunu `plugins.load.paths` listesine ekleyin, örnekleri uyarlayın ve Gateway’i yeniden başlatıp eklentiyi doğrulayın. OpenClaw başka bir konumdaysa uygulamanın başlatıldığı ortamda `JARVIS_OPENCLAW` değişkenini ayarlayın.

| İsteğe bağlı entegrasyon | Yerel OpenClaw ayarı |
| --- | --- |
| [Eklenti ve IMAP örneği](openclaw/jarvis-core-entry.example.json) | `plugins.entries.jarvis-core` altında kullanın. Sunucu ve kullanıcıyı girin. `JARVIS_IMAP_PASSWORD` değerini Gateway ortamından sağlayın. E-posta kullanmayacaksanız `config.mail` bölümünü çıkarın. |
| [Telegram örneği](openclaw/telegram-channel.example.json) | `channels.telegram` altında kullanın. Kanalı açmadan önce `tokenFile` için özel bir yerel dosya ve izin verilen kullanıcı kimliğini ayarlayın. Eklentinin göndereni doğrulayabilmesi için özel `~/.config/job-search/telegram.env` dosyasında `TELEGRAM_CHAT_ID` değerini sahibin sayısal kimliğiyle ayarlayın. |

Ses ve iş arama entegrasyonlarının ayrı yerel gereksinimleri vardır. TypeScript testlerini Node.js 22.18+ ile çalıştırın:

```sh
node --test openclaw/plugins/jarvis-core/*.test.ts
```

### Teknolojiler

| Katman | Teknoloji |
| --- | --- |
| macOS arayüzü | Swift, AppKit, WebKit |
| Araç yönlendirme ve politika | OpenClaw, TypeScript |
| Panel ve köprüler | Python, HTML, JavaScript |
| Entegrasyonlar | Telegram, IMAP |

OpenJarvis bileşenlerinin [ayrı lisansı](third_party/openjarvis/LICENSE) vardır.

</details>

---

Bu proje yapay zeka kodlama araçları (Claude Code) yardımıyla geliştirildi; kodu inceleyip test ettim.
