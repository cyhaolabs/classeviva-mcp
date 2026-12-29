# Client MCP, telefono e Discord

Per quasi tutti i client il modo più semplice è eseguire:

```bash
uvx classeviva-mcp setup
```

In alternativa, `uvx classeviva-mcp config --client <nome>` stampa il blocco pronto (JSON, TOML, YAML o comando) e il percorso esatto per il tuo sistema operativo. In modalità predefinita `stdio` il client avvia il server tramite pipe locali: non viene aperta alcuna porta di rete.

Con `uvx classeviva-mcp setup --remove` scolleghi i client. Per ogni file modificato direttamente, il comando mostra il percorso della copia creata subito prima della rimozione. Per riavere il file identico a com’era prima del collegamento, usa la copia di quel momento, se esiste. Se `setup` usa il comando del client, quel programma decide se creare una copia.

Su una rete scolastica il server usa automaticamente il proxy di sistema e verifica i certificati con il trust store del sistema operativo (`truststore`). Usa `classeviva-mcp doctor` (o `doctor --json`) per diagnosticare problemi senza esporre dati personali.

---

## I 13 client supportati

### Claude Desktop (`claude-desktop`)
Il modo più veloce è scaricare [il file per Claude Desktop](https://github.com/cyhaolabs/classeviva-mcp/releases/latest/download/classeviva-mcp.mcpb) e trascinarlo in Impostazioni → App desktop → Estensioni: Claude Desktop gestisce le credenziali dell’estensione separatamente da quelle del comando `login`. Se il file non si apre, aggiorna Claude Desktop oppure esegui `uvx classeviva-mcp setup --client claude-desktop`.

Per la configurazione manuale (JSON, chiave `mcpServers`), i percorsi standard sono `%APPDATA%\Claude\claude_desktop_config.json` su Windows, `~/Library/Application Support/Claude/claude_desktop_config.json` su macOS e `~/.config/Claude/claude_desktop_config.json` su Linux.

Su Windows, se esiste già `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude\claude_desktop_config.json`, `setup` usa quel file. [Windows legge prima la copia privata del pacchetto](https://learn.microsoft.com/en-us/windows/msix/desktop/desktop-to-uwp-behind-the-scenes) per le app con virtualizzazione di AppData. Se dopo il riavvio non vedi ClasseViva, apri **Impostazioni → Sviluppatore → Modifica configurazione** e confronta il percorso con quello stampato da `setup`.

### Claude Code (`claude-code`)
Usa il comando ufficiale `claude mcp add --scope user classeviva -- uvx classeviva-mcp` (stampato da `classeviva-mcp config --client claude-code`). Salva la voce nella configurazione globale `~/.claude.json` (`%USERPROFILE%\.claude.json` su Windows); per un singolo progetto puoi usare `.mcp.json`.

### Codex (`codex`)
Usa il comando ufficiale `codex mcp add classeviva -- uvx classeviva-mcp`, oppure incolla la sezione TOML `[mcp_servers.classeviva]` generata da `classeviva-mcp config --client codex` in `~/.codex/config.toml` (`%USERPROFILE%\.codex\config.toml` su Windows).

### Cursor (`cursor`)
Configurazione globale in `~/.cursor/mcp.json` (`%USERPROFILE%\.cursor\mcp.json` su Windows) o di progetto in `.cursor/mcp.json`, formato JSON con chiave `mcpServers` (`"type": "stdio"`). Puoi anche usare il pulsante 1-clic su `https://cyhao.dev/classeviva-mcp#cursor` oppure `classeviva-mcp setup --client cursor`.

### VS Code (`vscode`)
Usa il pulsante HTTPS nel README, il comando ufficiale `code --add-mcp '{"name":"classeviva","type":"stdio","command":"uvx","args":["classeviva-mcp"]}'`, oppure il JSON con chiave `servers` (generato da `config --client vscode`) nel profilo utente (`%APPDATA%\Code\User\mcp.json` su Windows, `~/Library/Application Support/Code/User/mcp.json` su macOS, `~/.config/Code/User/mcp.json` su Linux) o in `.vscode/mcp.json`. Nota: per il formato portabile globale di Copilot CLI il file è `~/.copilot/mcp-config.json` con chiave `mcpServers`.

### Windsurf (`windsurf`)
In Windsurf (Cortex/Devin) la configurazione JSON (`mcpServers`) si trova in `%APPDATA%\devin\mcp_config.json` su Windows e `~/.config/devin/mcp_config.json` su macOS/Linux. Le versioni precedenti di Windsurf usano invece `~/.codeium/windsurf/mcp_config.json` con lo stesso formato JSON: `classeviva-mcp setup` riconosce entrambi.

### Gemini CLI (`gemini-cli`)
Usa il comando ufficiale `gemini mcp add --scope user classeviva uvx classeviva-mcp` (generato da `config --client gemini-cli`). In alternativa aggiungi la voce sotto `mcpServers` nel file JSON `~/.gemini/settings.json` (`%USERPROFILE%\.gemini\settings.json` su Windows).

### Antigravity (`antigravity`)
Usa il comando ufficiale `agy mcp add classeviva uvx classeviva-mcp` (generato da `config --client antigravity`). La configurazione JSON globale (`mcpServers`) si trova in `~/.gemini/config/mcp_config.json` (`%USERPROFILE%\.gemini\config\mcp_config.json` su Windows), mentre a livello di workspace è `.agents/mcp_config.json`.

### opencode (`opencode`)
Il file è `~/.config/opencode/opencode.json` (o `.jsonc`, su Windows `%USERPROFILE%\.config\opencode\opencode.json`). **opencode v2** richiede la struttura JSON `"mcp": { "servers": { "classeviva": { "type": "local", "command": ["uvx", "classeviva-mcp"], "enabled": true } } }`. Su **opencode v1** la voce va invece direttamente sotto `"mcp": { "classeviva": { ... } }` senza `"servers"`. Se il file contiene commenti (`.jsonc`), `setup` non lo tocca e stampa il blocco da incollare.

### LM Studio (`lmstudio`)
Usa il pulsante HTTPS nel README oppure incolla il JSON (`mcpServers`) in `~/.lmstudio/mcp.json` (`%USERPROFILE%\.lmstudio\mcp.json` su Windows), apribile anche dentro l'app da **Program → Install → Edit mcp.json**.

### Zed (`zed`)
Zed usa la chiave JSON `"context_servers"` nel file `settings.json` (`%APPDATA%\Zed\settings.json` su Windows, `~/.config/zed/settings.json` su macOS/Linux; apribile anche con `zed: open settings file`). Genera il blocco con `classeviva-mcp config --client zed` o collegalo con `classeviva-mcp setup --client zed`.

### Goose (`goose`)
Goose legge la configurazione YAML (`extensions:`) da `%APPDATA%\Block\goose\config\config.yaml` su Windows e `~/.config/goose/config.yaml` su macOS/Linux. Genera il blocco YAML con `classeviva-mcp config --client goose`, usa `classeviva-mcp setup --client goose`, oppure aggiungilo in modo interattivo con `goose configure`.

### Generico (`generic`)
Per qualsiasi altro client MCP compatibile con `stdio` e formato standard `mcpServers`, esegui `classeviva-mcp config --client generic` e incolla il blocco JSON nella configurazione del client.

---

## Accesso remoto da app compatibili (Claude mobile, ChatGPT)

ChatGPT e le app mobile non supportano `stdio` locale: richiedono un endpoint HTTPS remoto. L'OAuth remoto autorizza un client a leggere **l'intero registro** (non è OAuth Google, non è multiutente, non è adatto a chat di gruppo). Il server ascolta solo su `127.0.0.1` e davanti serve un tunnel HTTPS fidato:

```bash
classeviva-mcp remote-setup
# Configura il tuo tunnel HTTPS verso 127.0.0.1:8765, poi:
classeviva-mcp serve --transport streamable-http --public-url https://<host-del-tunnel>
```

Aggiungi `https://<host-del-tunnel>/mcp` nel client remoto e autorizzalo nel browser con la passphrase del proprietario. Per script fidati sullo stesso computer puoi usare `--auth token` (`Authorization: Bearer …`). `remote-revoke` scollega i client gestiti; riavvia il server per sostituire un token bearer già caricato. Vedi [SECURITY.md](../SECURITY.md#transport).

---

## Discord

Il pacchetto **non** include un bot. Un ponte personalizzato deve applicare i controlli di seguito; non tutti i client supportano `resources/read`.

1. Accetta la richiesta solo in una DM con l'ID Discord del proprietario fissato in configurazione. Non fidarti di ID, canali o destinatari proposti dal modello. Rifiuta gruppo, guild e webhook pubblici.
2. Chiama `prepare_attachment` con `file_id` per Didattica o `notice_id` e `attachment_index` (da 0) per una circolare. `page=2` prepara **solo** il secondo foglio come PNG. Se il tool chiede conferma per una circolare, non ripetere con `allow_mark_as_read=True` finché l'utente non accetta.
3. Se il risultato è un `ResourceLink`, il ponte legge **quel** `uri` via `resources/read` sulla stessa istanza MCP autenticata. Non aprire URL esterni, non leggere file dal PC e non inoltrare blob, URI o base64 al modello. Il link è monouso e scade dopo 90 secondi. Leggi e valida MIME, nome, byte e limite prima di inviare.
4. Carica come [allegato nativo Discord](https://docs.discord.com/developers/reference#uploading-files) e conferma solo dopo che Discord accetta l'upload. Se il ponte non supporta gli allegati o il file è troppo grande, dillo. Offri `download_didactics_item` per salvare il file ClasseViva su una cartella indicata dall'utente; per Classroom mostra il link originale.

Il MCP limita il passaggio a 8 MiB per file. Il limite effettivo del ponte può essere più basso. Anche in DM, Discord conserva il file secondo la propria informativa: un logout dal MCP non cancella il messaggio.
