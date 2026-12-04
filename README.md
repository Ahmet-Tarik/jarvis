# JARVIS

## Türkçe

JARVIS, macOS menü çubuğundan çalışan bir kişisel asistandır. Swift ve AppKit uygulaması WebKit içinde durum panelini ve sohbeti gösterir. Python köprüleri panel verisini, hatırlatıcıları ve salt okunur IMAP erişimini sağlar. TypeScript ile yazılan OpenClaw eklentisi araçları, onay akışını ve Telegram üzerinden gelen komutları yönetir.

**Kurulum**

1. macOS, Xcode komut satırı araçları ve Python 3.11+ ile paket kökünde `python3 -m venv .venv` çalıştırın. Panel verisi üretmek için `.venv/bin/python hud/build.py` komutunu kullanın.
2. `sh app/build.sh` ile menü çubuğu uygulamasını derleyin. `open "$HOME/Applications/JARVIS.app"` ile açın. Kaynak klasörünü taşırsanız yeniden derleyin.
3. Sohbet ve araçlar için çalışan bir OpenClaw Gateway ve yapılandırılmış bir model gerekir. Eklenti klasörünün mutlak yolunu yerel OpenClaw yapılandırmasındaki `plugins.load.paths` listesine ekleyin. Aşağıdaki örnekleri belirtilen yapılandırma alanlarına uyarlayın, ardından Gateway'i yeniden başlatın ve eklentinin yüklendiğini kontrol edin. OpenClaw farklı bir konumdaysa menü çubuğu uygulamasını başlatan ortamda `JARVIS_OPENCLAW` değişkenini mutlak çalıştırılabilir dosya yoluna ayarlayın.

- [Eklenti ve IMAP örneği](openclaw/jarvis-core-entry.example.json) → `plugins.entries.jarvis-core`. IMAP sunucusu ve kullanıcı adını değiştirin. `JARVIS_IMAP_PASSWORD` değerini Gateway ortamından sağlayın. E-posta kullanmayacaksanız `config.mail` bölümünü çıkarın.
- [Telegram örneği](openclaw/telegram-channel.example.json) → `channels.telegram`. Bot tokenını yalnızca sizin okuyabileceğiniz bir yerel dosyada saklayın. Örnekteki yolu ve izin verilen kullanıcı kimliğini değiştirip kanalı etkinleştirin.

Ses ve iş arama köprüleri isteğe bağlıdır. Piper ve ses modeli, yerel model çalışma ortamı ve harici iş arama kurulumu kendi yapılandırmalarını gerektirir.

Bu proje yapay zeka kodlama araçları (Claude Code / Gemini) yardımıyla geliştirildi; kodu inceleyip test ettim.

## English

JARVIS is a macOS menu bar assistant. The Swift and AppKit application displays chat and a local dashboard in WebKit. Python bridges provide dashboard data, reminders, and read-only IMAP access. The TypeScript OpenClaw plugin handles tools, approval flows, and commands received through Telegram.

**Setup**

1. On macOS, install the Xcode command-line tools and Python 3.11+. From the source root, run `python3 -m venv .venv`, then run `.venv/bin/python hud/build.py` to generate dashboard data.
2. Run `sh app/build.sh`, then `open "$HOME/Applications/JARVIS.app"`. Rebuild if you move the source directory.
3. Chat and tools need a running OpenClaw Gateway and a configured model. Add the absolute path to `openclaw/plugins/jarvis-core` under `plugins.load.paths` in your local OpenClaw configuration. Adapt the examples below, restart the Gateway, and check that the plugin loaded. If your OpenClaw binary is elsewhere, set `JARVIS_OPENCLAW` to its absolute path in the menu bar app's launch environment.

- [Plugin and IMAP example](openclaw/jarvis-core-entry.example.json) → `plugins.entries.jarvis-core`. Replace the IMAP host and user, and supply `JARVIS_IMAP_PASSWORD` in the Gateway environment. Omit `config.mail` to skip email.
- [Telegram example](openclaw/telegram-channel.example.json) → `channels.telegram`. Store your bot token in a private local file. Replace the path and allowed user ID before enabling the channel.

Voice and job-search integrations are optional and require their own local dependencies and configuration.

This project was developed with the help of AI coding tools (Claude Code / Gemini). I reviewed and tested the code.

## Tests

Run `node --test openclaw/plugins/jarvis-core/*.test.ts` with Node.js 22.18+.

See `third_party/openjarvis/LICENSE` for the separate OpenJarvis license.
