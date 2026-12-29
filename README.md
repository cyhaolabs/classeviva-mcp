<!-- mcp-name: io.github.cyhaolabs/classeviva-mcp -->

<img src="https://raw.githubusercontent.com/cyhaolabs/classeviva-mcp/main/assets/icon.png" width="96" height="96" alt="Uno zaino con una spina elettrica">

# Chiedi alla tua AI che compiti hai domani.

Collega il registro ClasseViva a Claude, Codex, Cursor, VS Code, Gemini e altri: gira sul tuo computer, è gratis ed è un progetto indipendente (non è di Spaggiari).

> **La 1.8.0 arriva su PyPI tra poco.** Finché non c'è, nei comandi qui sotto scrivi `uvx --from https://github.com/cyhaolabs/classeviva-mcp/archive/refs/heads/main.zip classeviva-mcp` al posto di `uvx classeviva-mcp`.

*Also available in [English](https://github.com/cyhaolabs/classeviva-mcp/blob/main/README.en.md).*

![Esempio reale di classeviva-mcp demo](https://raw.githubusercontent.com/cyhaolabs/classeviva-mcp/main/assets/demo-output.png)

## Provalo subito, senza account

```bash
uvx classeviva-mcp demo
```

Mostra una giornata finta della classe 5BI con lezioni di oggi, compiti di domani e voto necessario in Matematica. Non usa la rete e non tocca il portachiavi.

## Installalo

### Claude Desktop, senza terminale

1. Scarica il file `.mcpb` dall'[ultima release](https://github.com/cyhaolabs/classeviva-mcp/releases/latest).
2. Apri **Claude Desktop → Impostazioni → Estensioni** e trascina il file nella finestra.
3. Clicca **Installa** e inserisci codice utente (o email) e password ClasseViva. Claude Desktop gestisce le credenziali dell’estensione separatamente da quelle salvate con il comando `login`.

Se Claude Desktop non apre il file `.mcpb`, aggiorna l’app oppure usa il comando qui sotto.

### Con un comando (tutti i client)

```bash
uvx classeviva-mcp setup
```

Ti guida nell’accesso, trova i client AI, mostra le modifiche e controlla che il server risponda. Prima di modificare direttamente un file esistente, `setup` ne salva una copia. Quando usa il comando del client, è quel programma a decidere se creare una copia.

Se dopo il riavvio di Claude Desktop non vedi ClasseViva, apri **Impostazioni → Sviluppatore → Modifica configurazione** e controlla che il file sia quello indicato da `setup`.

Se non hai ancora `uv`, installalo con una riga:

- **Windows (PowerShell):** `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- **macOS / Linux:** `curl -LsSf https://astral.sh/uv/install.sh | sh`

### Fallo fare al tuo agente

Copia e incolla questo messaggio nella chat del tuo assistente AI:

> Installa e configura `classeviva-mcp` usando `uvx classeviva-mcp setup --yes`. Non chiedermi mai la password in chat: se manca il login avvia `uvx classeviva-mcp login --browser` così inserisco le credenziali nella pagina locale sul mio computer.

### Pulsanti rapidi

[![Installa in VS Code](https://img.shields.io/badge/VS%20Code-Installa%20MCP-007ACC?logo=visualstudiocode&logoColor=white)](https://vscode.dev/redirect/mcp/install?name=classeviva&config=%7B%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22classeviva-mcp%22%5D%7D)
[![Installa in Cursor](https://img.shields.io/badge/Cursor-Installa%20MCP-111111?logo=cursor&logoColor=white)](https://cyhao.dev/classeviva-mcp#cursor)
[![Installa in LM Studio](https://img.shields.io/badge/LM%20Studio-Installa%20MCP-4B32C3)](https://lmstudio.ai/install-mcp?name=classeviva&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJjbGFzc2V2aXZhLW1jcCJdfQ%3D%3D)

Dopo il pulsante, fai il login una sola volta nel terminale con `uvx classeviva-mcp login` (oppure `uvx classeviva-mcp login --browser`). Per la configurazione manuale di tutti i 13 client vedi [docs/clients.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/docs/clients.md).

## Che cosa puoi chiedere

| Domanda | Che cosa torna |
| --- | --- |
| «Che compiti e verifiche ho domani?» | L'elenco ordinato di compiti e verifiche da ClasseViva e Google Classroom, con segnalazione se una fonte non risponde. |
| «Che voto mi serve in Matematica per arrivare al 6?» | La media ponderata attuale e il voto esatto necessario nella prossima verifica (o in due verifiche). |
| «Che cosa ha spiegato il prof prima dell'ultima verifica?» | Gli argomenti delle lezioni svolte in classe nelle settimane precedenti. |
| «Ci sono circolari nuove per la 5BI?» | Le circolari della bacheca distinte tra nuove, già viste dall'AI e già lette sul registro. |
| «Leggi solo la parte della 5BI nella circolare dell'orario.» | Estrae solo le pagine o colonne della tua classe da PDF ed Excel, oppure prepara una singola pagina come immagine. |
| «Quando è il prossimo ponte o giorno di vacanza?» | Le prossime festività e i ponti dal calendario scolastico ufficiale. |

## I tuoi dati

- **Password.** Il comando `login` usa il portachiavi del computer o, su Windows, un file cifrato legato al tuo utente. Se manca un archivio sicuro, l’opzione `--allow-insecure-plaintext` permette di salvare la password in chiaro. Evitala e non scrivere mai la password in chat.
- **Dati accessibili.** Il client AI può leggere più dati di quelli che hai chiesto e inviarli al suo fornitore. Per esempio, per rispondere su un voto può leggere tutti i voti della materia. Il connettore gira sul tuo PC e contatta Spaggiari e, se colleghi Classroom, Google. Non gestiamo un server centrale.
- **Circolari.** Aprire una circolare nuova la segna come letta sul registro. Spetta all’assistente chiederti prima il «sì». Il programma riceve la scelta dall’assistente e non può verificare la tua risposta in chat. Con le impostazioni predefinite, se non sa se la circolare è già letta, non la apre. Il programma non giustifica assenze, non consegna compiti e non invia messaggi.
- **Cancellazione.** Chiudi il client AI ed esegui `classeviva-mcp wipe` per cancellare le credenziali e i dati salvati dal programma. Anche `logout --purge` rimuove le credenziali, le sessioni e i dati locali gestiti. Per rimuovere le credenziali dell’estensione usa le impostazioni di Claude Desktop. Restano le variabili d’ambiente, i file dei client e le chat già inviate. Vedi [PRIVACY.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/PRIVACY.md).

## Se sei un agente

Segui questi passi esatti per installare e verificare `classeviva-mcp` senza mai chiedere credenziali in chat (vedi anche [llms-install.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/llms-install.md) e [llms.txt](https://github.com/cyhaolabs/classeviva-mcp/blob/main/llms.txt)):

1. **Controlla i client installati senza modificare file:**
   ```bash
   uvx classeviva-mcp setup --dry-run --json
   ```
   Uscita attesa: JSON con `detected_clients`, `login.required` (`true`/`false`), `changes` e `next_step`.

2. **Se `login.required` è `true`, apri il login locale nel browser dell'utente:**
   ```bash
   uvx classeviva-mcp login --browser --json
   ```
   Apre una pagina monouso su `127.0.0.1` (scade dopo 5 minuti). L'uscita su stdout è solo `{"ok": true, "status": "connected"}` oppure `{"ok": false, "status": "..."}`.

3. **Collega i client rilevati (o uno specifico) e verifica l'avvio MCP:**
   ```bash
   uvx classeviva-mcp setup --yes --no-login --json
   # Oppure per client specifici:
   uvx classeviva-mcp setup --client cursor --client claude-desktop --yes --no-login --json
   ```
   Uscita attesa: JSON con `"ok": true`, `"server_check": {"ran": true, "ok": true, "tools_count": 22}` e `"next_step"`. Se un file ha commenti JSONC/TOML/YAML, `setup` non lo modifica e restituisce `"status": "manual_required"` con `path` e `snippet`.

4. **Verifica la connessione a Spaggiari senza esporre dati personali:**
   ```bash
   uvx classeviva-mcp doctor --json
   ```
   Uscita attesa: JSON con `"ok": true`, `"spaggiari": {"login_ok": true, "subjects_ok": true}` e percorsi oscurati con `~`.

5. **Per collaudi senza account (zero rete, zero portachiavi):**
   ```bash
   uvx classeviva-mcp serve --demo
   ```

**Che cosa NON fare:**
- **Non chiedere mai** email, codice utente, password ClasseViva o link `.ics` di Classroom in chat.
- **Non scrivere** password o token nei file di configurazione dei client MCP.
- **Non passare** `allow_mark_as_read=True` a `read_notice_pdf` o `prepare_attachment` senza consenso esplicito dell'utente.
- **Non modificare a mano** file con commenti se `setup` segnala `manual_required`: mostra `path` e `snippet` all'utente.

## Domande frequenti

**Devo saper programmare?**
No. Con Claude Desktop ti basta scaricare e aprire il file `.mcpb`. Con gli altri client basta incollare un solo comando (`uvx classeviva-mcp setup`).

**Funziona se entro su ClasseViva solo con Google o SPID?**
L'API di ClasseViva richiede una password ClasseViva. Dal portale web di ClasseViva puoi impostarne una dedicata, poi fare il login con quella.

**Posso provarlo prima di mettere le mie credenziali?**
Sì: `uvx classeviva-mcp demo` nel terminale, oppure `uvx classeviva-mcp serve --demo` (o `CLASSEVIVA_DEMO=1`) per provare tutti i 22 strumenti con dati finti della classe 5BI.

**Posso usarlo su un PC scolastico o condiviso?**
Meglio evitarlo su account Windows/Linux condivisi (il portachiavi protegge dagli altri utenti del sistema, non da chi usa lo stesso account). Se devi farlo, esegui `classeviva-mcp wipe --yes` prima di uscire. Vedi [SECURITY.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/SECURITY.md#computer-pubblici-o-condivisi).

---

## Dettagli tecnici

<details>
<summary>Tutti i 22 strumenti MCP e i 6 prompt pronti</summary>

In modalità personale sono registrati **22 strumenti**, **6 prompt** e **8 risorse** (più risorse temporanee per gli allegati). Con `CLASSEVIVA_READ_ONLY_MODE=true` restano attivi solo `get_today_context`, `list_notices`, `read_notice_pdf` e il prompt `notices_brief`.

| Categoria | Strumenti MCP | Note |
| --- | --- | --- |
| Contesto e orario | `get_today_context`, `update_student_context`, `save_class_timetable`, `get_snapshot` | Data/ora `Europe/Rome`, materie, lezioni di oggi e del prossimo giorno scolastico; orario completo su richiesta (`include_timetable=True`). |
| Studio quotidiano | `get_homework`, `get_agenda`, `get_lessons` | `get_homework` unisce Agenda ClasseViva e Google Classroom con avvisi in caso di copertura parziale. |
| Valutazioni e presenze | `get_grades`, `calculate_grade_target`, `get_absences`, `get_notes` | Media ponderata, voto necessario, assenze/ritardi da giustificare (`unjustified_count`) e note disciplinari (escluse da `get_snapshot`). |
| Materiali e Classroom | `list_didactics`, `search_materials`, `get_classroom_announcements`, `read_didactics_item`, `download_didactics_item`, `prepare_attachment` | Risultati paginati; estrazione testo senza salvare file; allegati temporanei (anche singola pagina PDF come PNG). |
| Bacheca e scuola | `list_notices`, `read_notice_pdf`, `get_calendar`, `get_documents`, `get_schoolbooks` | Con `allow_mark_as_read=False` (predefinito), se il programma non sa se la circolare è già letta, non la apre. |

**Prompt MCP:** `setup`, `daily_brief`, `recovery_plan`, `notices_brief`, `recap-settimanale`, `piano-recupero-materie`.

Codice sorgente: [src/classeviva_mcp/server.py](https://github.com/cyhaolabs/classeviva-mcp/blob/main/src/classeviva_mcp/server.py).

</details>

<details>
<summary>Tutti i comandi da terminale</summary>

Il pacchetto installa sia `classeviva-mcp` sia l'alias breve `classeviva`.

Per scollegare i client usa `uvx classeviva-mcp setup --remove`. Quando modifica un file, mostra il percorso della copia creata subito prima della rimozione. Per riavere il file identico a com’era prima del collegamento, ripristina la copia creata allora, se esiste.

**Per chi usa script** — Dalla 1.8.0, se mancano le credenziali richieste, `homework`, `materials` e `announcements` terminano con codice `1`.

| Gruppo | Comandi | Descrizione |
| --- | --- | --- |
| Avvio e configurazione | `setup`, `demo`, `login [--browser]`, `config --client <nome>`, `doctor [--json]`, `logout [--purge]`, `wipe` | Setup completo e ripetibile, prova offline, login sicuro da terminale o browser locale, config per 13 client, diagnostica e pulizia. |
| Dati (JSON / `--compact`) | `today`, `agenda`, `homework`, `lessons`, `grades`, `absences`, `notices`, `materials`, `announcements`, `snapshot` | Lettura diretta da terminale o script con filtri (`--subject`, `--days`, `--query`, `--limit`, `--unread`). |
| Google Classroom | `classroom setup`, `classroom login`, `classroom logout`, `set-classroom-url` | OAuth PKCE in sola lettura oppure feed `.ics` privato. |
| Server e accesso remoto | `serve [--demo]`, `remote-setup`, `remote-revoke` | Trasporto `stdio` locale (default) o `streamable-http` con OAuth 2.1 o token bearer. |

Implementazione: [src/classeviva_mcp/__main__.py](https://github.com/cyhaolabs/classeviva-mcp/blob/main/src/classeviva_mcp/__main__.py).

</details>

<details>
<summary>Google Classroom (opzionale)</summary>

Puoi aggiungere Google Classroom in sola lettura (corsi, compiti, materiali con link Drive e annunci dello Stream):

```bash
classeviva-mcp classroom setup
classeviva-mcp classroom login --shred-file
```

Se l'amministratore scolastico blocca le app OAuth esterne, usa `classeviva-mcp set-classroom-url` per leggere almeno le scadenze via `.ics`. Guida completa in [docs/classroom.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/docs/classroom.md).

</details>

<details>
<summary>Client supportati, telefono e Discord</summary>

- **13 client desktop/CLI:** Claude Desktop, Claude Code, Codex, Cursor, VS Code, Windsurf, Gemini CLI, Antigravity, opencode, LM Studio, Zed, Goose e configurazione generica (`mcpServers`). Percorsi esatti e note di compatibilità in [docs/clients.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/docs/clients.md).
- **Telefono (Claude mobile / ChatGPT):** accesso remoto self-hosted via `streamable-http` + OAuth 2.1 dietro un tunnel HTTPS (Tailscale Funnel o Cloudflare Tunnel). Istruzioni in [docs/clients.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/docs/clients.md#accesso-remoto-da-app-compatibili).
- **Discord:** il pacchetto non include un bot; vedi il [contratto per il ponte](https://github.com/cyhaolabs/classeviva-mcp/blob/main/docs/clients.md#discord) per inviare allegati solo nella DM del proprietario.

</details>

<details>
<summary>Sicurezza sotto il cofano</summary>

- **Salvataggio delle credenziali.** Il comando `login` verifica la password con Spaggiari prima di salvarla. Di norma usa il portachiavi del sistema o la cifratura di Windows (DPAPI). Vedi [credentials.py](https://github.com/cyhaolabs/classeviva-mcp/blob/main/src/classeviva_mcp/credentials.py).
- **Login browser locale (`--browser`):** ascolto solo su `127.0.0.1` con porta casuale, segreto monouso nel percorso, scadenza a 5 minuti, limite 5 tentativi, controlli `Host`/`Origin`/CSRF, limite dimensione corpo, CSP stretta e zero log delle richieste in [src/classeviva_mcp/browser_login.py](https://github.com/cyhaolabs/classeviva-mcp/blob/main/src/classeviva_mcp/browser_login.py).
- **Rete e SSRF:** allowlist host per iCal e allegati (`*.spaggiari.eu`), rispetto di proxy e certificati TLS di sistema (`truststore`), limiti di download in streaming e verifica dello stato di lettura delle circolari in [src/classeviva_mcp/client.py](https://github.com/cyhaolabs/classeviva-mcp/blob/main/src/classeviva_mcp/client.py) e [src/classeviva_mcp/classroom_auth.py](https://github.com/cyhaolabs/classeviva-mcp/blob/main/src/classeviva_mcp/classroom_auth.py).

Documentazione completa: [PRIVACY.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/PRIVACY.md) · [SECURITY.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/SECURITY.md).

</details>

<details>
<summary>Sviluppo</summary>

```bash
uv sync --extra dev
uv run pytest -q
uv run ruff check src tests
uv run mypy src
```

[Changelog](https://github.com/cyhaolabs/classeviva-mcp/blob/main/CHANGELOG.md) · [Contribuire](https://github.com/cyhaolabs/classeviva-mcp/blob/main/CONTRIBUTING.md) · [Licenza MIT](https://github.com/cyhaolabs/classeviva-mcp/blob/main/LICENSE) · [Crediti e avvisi](https://github.com/cyhaolabs/classeviva-mcp/blob/main/NOTICE.md) · [llms.txt](https://github.com/cyhaolabs/classeviva-mcp/blob/main/llms.txt) · [llms-install.md](https://github.com/cyhaolabs/classeviva-mcp/blob/main/llms-install.md)

</details>
