"""Offline demo mode backed by realistic MockTransport fixtures (zero network, zero keyring)."""

from __future__ import annotations

import atexit
import json
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pymupdf

from classeviva_mcp.credentials import CredentialStore, StoredCredentials
from classeviva_mcp.models import ClassTimetable, StudentContext, TimetableSlot, current_school_year_str, now_rome

DEMO_NOTICE = (
    "MODALITÀ PROVA: dati inventati per la classe 5BI (nessuna connessione a ClasseViva o Google, "
    "nessun accesso al portachiavi)."
)
DEMO_STUDENT_ID = "0005012"
DEMO_IDENT = "S0005012D"


def _make_demo_pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line)
        y += 20
    return bytes(doc.tobytes())


def _demo_timetable(today: date) -> ClassTimetable:
    schedule = {
        "Lunedi": [
            TimetableSlot(hour=1, start_time="08:00", end_time="09:00", subject="Matematica", room="Aula 12", teacher="Conti"),
            TimetableSlot(hour=2, start_time="09:00", end_time="10:00", subject="Informatica", room="Lab 2", teacher="Ferri"),
            TimetableSlot(hour=3, start_time="10:00", end_time="11:00", subject="Sistemi e Reti", room="Lab 1", teacher="Rinaldi"),
        ],
        "Martedi": [
            TimetableSlot(hour=1, start_time="08:00", end_time="09:00", subject="Italiano", room="Aula 12", teacher="Greco"),
            TimetableSlot(hour=2, start_time="09:00", end_time="10:00", subject="Matematica", room="Aula 12", teacher="Conti"),
            TimetableSlot(hour=3, start_time="10:00", end_time="11:00", subject="Inglese", room="Aula 12", teacher="Moretti"),
        ],
        "Mercoledi": [
            TimetableSlot(hour=1, start_time="08:00", end_time="09:00", subject="Sistemi e Reti", room="Lab 1", teacher="Rinaldi"),
            TimetableSlot(hour=2, start_time="09:00", end_time="10:00", subject="Informatica", room="Lab 2", teacher="Ferri"),
            TimetableSlot(hour=3, start_time="10:00", end_time="11:00", subject="Matematica", room="Aula 12", teacher="Conti"),
        ],
        "Giovedi": [
            TimetableSlot(hour=1, start_time="08:00", end_time="09:00", subject="Informatica", room="Lab 2", teacher="Ferri"),
            TimetableSlot(hour=2, start_time="09:00", end_time="10:00", subject="Italiano", room="Aula 12", teacher="Greco"),
            TimetableSlot(hour=3, start_time="10:00", end_time="11:00", subject="Inglese", room="Aula 12", teacher="Moretti"),
        ],
        "Venerdi": [
            TimetableSlot(hour=1, start_time="08:00", end_time="09:00", subject="Matematica", room="Aula 12", teacher="Conti"),
            TimetableSlot(hour=2, start_time="09:00", end_time="10:00", subject="Sistemi e Reti", room="Lab 1", teacher="Rinaldi"),
            TimetableSlot(hour=3, start_time="10:00", end_time="11:00", subject="Informatica", room="Lab 2", teacher="Ferri"),
        ],
    }
    return ClassTimetable(
        school_class="5BI",
        valid_from=(today - timedelta(days=30)).isoformat(),
        schedule=schedule,
    )


class DemoCredentialStore(CredentialStore):
    """Isolated, keyring-free store living in a temporary directory for demo mode."""

    def __init__(self) -> None:
        self._tmp_root = Path(tempfile.mkdtemp(prefix="classeviva-demo-"))
        atexit.register(shutil.rmtree, self._tmp_root, True)
        super().__init__(fallback_dir=self._tmp_root / "data", allow_insecure_plaintext=True)
        self._dpapi = False
        today = now_rome().date()
        ctx = StudentContext(
            school_class="5BI",
            course_name="Informatica (modalità prova)",
            register_number=4,
            custom_notes="Dati dimostrativi locali: nessuna connessione esterna.",
            school_year=current_school_year_str(),
            timetable=_demo_timetable(today),
        )
        self.save_student_context(ctx)

    def load(self) -> StoredCredentials:
        return StoredCredentials(
            username=DEMO_IDENT,
            password="demo-local-only",
            source="demo",
        )

    def has_classroom_ical_url(self) -> bool:
        return False

    def load_classroom_sources(self) -> tuple[str, str]:
        return "", ""

    def load_classroom_grant(self) -> dict[str, Any]:
        return {}

    def save_session(self, session_data: dict[str, Any]) -> None:
        return None


class _DemoClassroomTokens:
    """In-memory Classroom token stub for demo mode (never touches keyring or Google)."""

    async def access_token(self, store: CredentialStore) -> str:
        return "demo-classroom-token"


def build_demo_spaggiari_transport(base_date: date | None = None) -> httpx.MockTransport:
    """Builds an httpx.MockTransport serving coherent fake Spaggiari REST v1 responses."""
    today = base_date or now_rome().date()
    d = lambda offset: (today + timedelta(days=offset)).isoformat()  # noqa: E731

    notice_read_state: dict[str, bool] = {"901": True, "902": False, "903": True}

    pdf_orario = _make_demo_pdf(
        [
            "MODALITA PROVA - Circolare n. 901",
            "Orario definitivo classe 5BI - Informatica (Istituto Tecnico Esempio).",
            "Lunedi: 08:00 Matematica, 09:00 Informatica, 10:00 Sistemi e Reti.",
            "Dati inventati: nessuna connessione al registro reale.",
        ]
    )
    pdf_uscita = _make_demo_pdf(
        [
            "MODALITA PROVA - Circolare n. 902",
            f"Uscita didattica classe 5BI prevista per il {d(10)} al Museo della Scienza.",
            "Consegnare l'autorizzazione firmata entro tre giorni.",
        ]
    )
    pdf_dispensa = _make_demo_pdf(
        [
            "MODALITA PROVA - Dispensa Sistemi e Reti (5BI)",
            "Configurazione VLAN 802.1Q, trunk e routing inter-VLAN con esempi pratici.",
            "Ripasso consigliato per la verifica della prossima settimana.",
        ]
    )
    pdf_derivate = _make_demo_pdf(
        [
            "MODALITA PROVA - Esercizi di Matematica (5BI)",
            "Studio di funzione: dominio, limiti, asintoti e derivate prime.",
            "Completare gli esercizi da 1 a 6 a pagina 214.",
        ]
    )
    txt_sql = (
        b"MODALITA PROVA - Appunti SQL 5BI\n"
        b"Ripasso JOIN, GROUP BY, HAVING e normalizzazione fino alla 3NF.\n"
    )

    agenda_items: list[dict[str, Any]] = [
        {
            "evtId": 1001,
            "evtDatetimeBegin": f"{d(1)}T08:00:00+01:00",
            "subjectDesc": "MATEMATICA",
            "notes": "Esercizi su derivate e studio di funzione (p. 214 nn. 1-6)",
            "evtCode": "AGHW",
            "authorName": "CONTI ELENA",
        },
        {
            "evtId": 1002,
            "evtDatetimeBegin": f"{d(1)}T09:00:00+01:00",
            "subjectDesc": "INFORMATICA",
            "notes": "Completare le query SQL con JOIN e GROUP BY sul database biblioteca",
            "evtCode": "AGHW",
            "authorName": "FERRI MARCO",
        },
        {
            "evtId": 1003,
            "evtDatetimeBegin": f"{d(3)}T08:00:00+01:00",
            "subjectDesc": "MATEMATICA",
            "notes": "Verifica scritta su limiti e derivate (recupero media)",
            "evtCode": "AGNT",
            "authorName": "CONTI ELENA",
        },
        {
            "evtId": 1004,
            "evtDatetimeBegin": f"{d(5)}T10:00:00+01:00",
            "subjectDesc": "SISTEMI E RETI",
            "notes": "Interrogazione orale su VLAN, subnetting e firewall",
            "evtCode": "AGNT",
            "authorName": "RINALDI DAVIDE",
        },
        {
            "evtId": 1005,
            "evtDatetimeBegin": f"{d(2)}T11:00:00+01:00",
            "subjectDesc": "ITALIANO",
            "notes": "Portare il volume di letteratura per l'analisi del testo",
            "evtCode": "AGNT",
            "authorName": "GRECO SARA",
        },
    ]

    lessons_items: list[dict[str, Any]] = [
        {
            "evtId": 2001,
            "evtDate": d(0),
            "subjectDesc": "MATEMATICA",
            "lessonType": "Lezione",
            "lessonArg": "Derivate di funzioni composte ed esercizi guidati per la verifica",
            "authorName": "CONTI ELENA",
            "evtHPos": 1,
        },
        {
            "evtId": 2002,
            "evtDate": d(0),
            "subjectDesc": "INFORMATICA",
            "lessonType": "Laboratorio",
            "lessonArg": "Query SQL avanzate: LEFT JOIN, GROUP BY e sottoquery",
            "authorName": "FERRI MARCO",
            "evtHPos": 2,
        },
        {
            "evtId": 2003,
            "evtDate": d(0),
            "subjectDesc": "SISTEMI E RETI",
            "lessonType": "Laboratorio",
            "lessonArg": "Configurazione trunk 802.1Q e routing inter-VLAN",
            "authorName": "RINALDI DAVIDE",
            "evtHPos": 3,
        },
        {
            "evtId": 2004,
            "evtDate": d(-2),
            "subjectDesc": "ITALIANO",
            "lessonType": "Lezione",
            "lessonArg": "Giovanni Verga e il ciclo dei Vinti: lettura e commento",
            "authorName": "GRECO SARA",
            "evtHPos": 1,
        },
        {
            "evtId": 2005,
            "evtDate": d(-3),
            "subjectDesc": "INGLESE",
            "lessonType": "Lezione",
            "lessonArg": "Technical English: writing clear API documentation",
            "authorName": "MORETTI LUCA",
            "evtHPos": 2,
        },
    ]

    grades_items = [
        {
            "evtId": 3001,
            "subjectDesc": "MATEMATICA",
            "decimalValue": 5.5,
            "displayValue": "5½",
            "weightFactor": 1.0,
            "evtDate": d(-14),
            "periodDesc": "Primo Quadrimestre",
            "componentDesc": "Scritto",
            "notesForFamily": "Buona impostazione, qualche errore di calcolo sui limiti.",
        },
        {
            "evtId": 3002,
            "subjectDesc": "MATEMATICA",
            "decimalValue": 5.0,
            "displayValue": "5",
            "weightFactor": 1.0,
            "evtDate": d(-6),
            "periodDesc": "Primo Quadrimestre",
            "componentDesc": "Orale",
            "notesForFamily": "Rivedere le regole di derivazione.",
        },
        {
            "evtId": 3003,
            "subjectDesc": "INFORMATICA",
            "decimalValue": 8.0,
            "displayValue": "8",
            "weightFactor": 1.0,
            "evtDate": d(-10),
            "periodDesc": "Primo Quadrimestre",
            "componentDesc": "Pratico",
            "notesForFamily": "Ottima progettazione del database relazionale.",
        },
        {
            "evtId": 3004,
            "subjectDesc": "SISTEMI E RETI",
            "decimalValue": 7.5,
            "displayValue": "7½",
            "weightFactor": 1.0,
            "evtDate": d(-8),
            "periodDesc": "Primo Quadrimestre",
            "componentDesc": "Laboratorio",
            "notesForFamily": "Configurazione switch corretta.",
        },
        {
            "evtId": 3005,
            "subjectDesc": "ITALIANO",
            "decimalValue": 7.0,
            "displayValue": "7",
            "weightFactor": 1.0,
            "evtDate": d(-12),
            "periodDesc": "Primo Quadrimestre",
            "componentDesc": "Scritto",
            "notesForFamily": "Esposizione chiara e ben argomentata.",
        },
        {
            "evtId": 3006,
            "subjectDesc": "INGLESE",
            "decimalValue": 7.5,
            "displayValue": "7½",
            "weightFactor": 1.0,
            "evtDate": d(-4),
            "periodDesc": "Primo Quadrimestre",
            "componentDesc": "Orale",
            "notesForFamily": "Buona fluidità nella presentazione tecnica.",
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path

        if path.endswith("/auth/login"):
            return httpx.Response(
                200,
                json={
                    "ident": DEMO_IDENT,
                    "firstName": "GIULIA",
                    "lastName": "BIANCHI",
                    "token": "demo-token-local-only",
                },
            )

        if path.endswith("/cards") or path.endswith("/card"):
            return httpx.Response(
                200,
                json={
                    "cards": [
                        {
                            "usrId": int(DEMO_STUDENT_ID),
                            "firstName": "GIULIA",
                            "lastName": "BIANCHI",
                            "classDesc": "5BI",
                            "schName": "Istituto Tecnico Esempio",
                            "schCity": "Città di Prova",
                        }
                    ]
                },
            )

        if path.endswith("/subjects"):
            return httpx.Response(
                200,
                json={
                    "subjects": [
                        {"id": 1, "description": "MATEMATICA", "teachers": [{"teacherName": "CONTI ELENA"}]},
                        {"id": 2, "description": "INFORMATICA", "teachers": [{"teacherName": "FERRI MARCO"}]},
                        {"id": 3, "description": "SISTEMI E RETI", "teachers": [{"teacherName": "RINALDI DAVIDE"}]},
                        {"id": 4, "description": "ITALIANO", "teachers": [{"teacherName": "GRECO SARA"}]},
                        {"id": 5, "description": "INGLESE", "teachers": [{"teacherName": "MORETTI LUCA"}]},
                    ]
                },
            )

        if "/agenda/all/" in path:
            parts = path.rsplit("/", 2)
            s_raw, e_raw = parts[-2], parts[-1]
            s_iso = f"{s_raw[:4]}-{s_raw[4:6]}-{s_raw[6:8]}" if len(s_raw) == 8 else "0000-01-01"
            e_iso = f"{e_raw[:4]}-{e_raw[4:6]}-{e_raw[6:8]}" if len(e_raw) == 8 else "9999-12-31"
            filtered = [ev for ev in agenda_items if s_iso <= ev["evtDatetimeBegin"][:10] <= e_iso]
            return httpx.Response(200, json={"agenda": filtered})

        if "/lessons/" in path:
            parts = path.rsplit("/", 2)
            s_raw, e_raw = parts[-2], parts[-1]
            s_iso = f"{s_raw[:4]}-{s_raw[4:6]}-{s_raw[6:8]}" if len(s_raw) == 8 else "0000-01-01"
            e_iso = f"{e_raw[:4]}-{e_raw[4:6]}-{e_raw[6:8]}" if len(e_raw) == 8 else "9999-12-31"
            filtered = [ls for ls in lessons_items if s_iso <= ls["evtDate"] <= e_iso]
            return httpx.Response(200, json={"lessons": filtered})

        if path.endswith("/grades"):
            return httpx.Response(200, json={"grades": grades_items})

        if path.endswith("/absences/details"):
            return httpx.Response(
                200,
                json={
                    "events": [
                        {"evtId": 4001, "evtDate": d(-12), "evtCode": "ABA0", "isJustified": True, "justifReasonDesc": "Motivi di salute"},
                        {"evtId": 4002, "evtDate": d(-5), "evtCode": "ABR1", "isJustified": True, "justifReasonDesc": "Ritardo autobus"},
                        {"evtId": 4003, "evtDate": d(-2), "evtCode": "ABR0", "isJustified": False, "justifReasonDesc": ""},
                    ]
                },
            )

        if path.endswith("/noticeboard"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "pubId": 901,
                            "evtCode": "CF",
                            "cntTitle": "Orario definitivo classe 5BI (modalità prova)",
                            "pubDT": f"{d(-3)}T09:30:00",
                            "cntCategory": "Orario",
                            "readStatus": notice_read_state["901"],
                            "attachments": [{"attachNum": 1, "fileName": "orario_5bi_demo.pdf"}],
                        },
                        {
                            "pubId": 902,
                            "evtCode": "CF",
                            "cntTitle": "Uscita didattica 5BI al Museo della Scienza (modalità prova)",
                            "pubDT": f"{d(-1)}T11:00:00",
                            "cntCategory": "Visite didattiche",
                            "readStatus": notice_read_state["902"],
                            "attachments": [{"attachNum": 1, "fileName": "uscita_didattica_5bi.pdf"}],
                        },
                        {
                            "pubId": 903,
                            "evtCode": "CF",
                            "cntTitle": "Assemblea di istituto mensile (modalità prova)",
                            "pubDT": f"{d(-5)}T08:15:00",
                            "cntCategory": "Comunicazioni",
                            "readStatus": notice_read_state["903"],
                            "attachments": [],
                        },
                    ]
                },
            )

        if "/noticeboard/read/" in path:
            pub_id = path.split("/noticeboard/read/")[1].split("/")[1]
            notice_read_state[pub_id] = True
            bodies = {
                "901": "Circolare dimostrativa n. 901: orario definitivo della classe 5BI.",
                "902": f"Circolare dimostrativa n. 902: uscita didattica della 5BI prevista il {d(10)}.",
                "903": "Circolare dimostrativa n. 903: assemblea di istituto nella mattinata di venerdì.",
            }
            return httpx.Response(200, json={"item": {"cntText": bodies.get(pub_id, "Circolare dimostrativa.")}})

        if "/noticeboard/attach/" in path:
            pub_id = path.split("/noticeboard/attach/")[1].split("/")[1]
            payload = pdf_uscita if pub_id == "902" else pdf_orario
            return httpx.Response(200, content=payload, headers={"content-type": "application/pdf"})

        if path.endswith("/didactics"):
            return httpx.Response(
                200,
                json={
                    "didactics": [
                        {
                            "teacherId": 10,
                            "teacherName": "RINALDI DAVIDE",
                            "folders": [
                                {
                                    "folderId": 501,
                                    "folderName": "Sistemi e Reti 5BI",
                                    "lastShareDT": f"{d(-1)}T10:00:00",
                                    "contents": [
                                        {
                                            "contentId": 101,
                                            "contentName": "dispensa_reti_vlan_demo.pdf",
                                            "lastShareDT": f"{d(-1)}T10:00:00",
                                            "fileType": "pdf",
                                            "sizeBytes": len(pdf_dispensa),
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "teacherId": 11,
                            "teacherName": "CONTI ELENA",
                            "folders": [
                                {
                                    "folderId": 502,
                                    "folderName": "Matematica 5BI",
                                    "lastShareDT": f"{d(-2)}T12:00:00",
                                    "contents": [
                                        {
                                            "contentId": 102,
                                            "contentName": "esercizi_derivate_demo.pdf",
                                            "lastShareDT": f"{d(-2)}T12:00:00",
                                            "fileType": "pdf",
                                            "sizeBytes": len(pdf_derivate),
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "teacherId": 12,
                            "teacherName": "FERRI MARCO",
                            "folders": [
                                {
                                    "folderId": 503,
                                    "folderName": "Informatica 5BI",
                                    "lastShareDT": f"{d(0)}T09:30:00",
                                    "contents": [
                                        {
                                            "contentId": 103,
                                            "contentName": "appunti_sql_demo.txt",
                                            "lastShareDT": f"{d(0)}T09:30:00",
                                            "fileType": "txt",
                                            "sizeBytes": len(txt_sql),
                                        }
                                    ],
                                }
                            ],
                        },
                    ]
                },
            )

        if "/didactics/item/" in path:
            cid = path.rsplit("/", 1)[-1]
            files_map: dict[str, tuple[bytes, str, str]] = {
                "101": (pdf_dispensa, "dispensa_reti_vlan_demo.pdf", "application/pdf"),
                "102": (pdf_derivate, "esercizi_derivate_demo.pdf", "application/pdf"),
                "103": (txt_sql, "appunti_sql_demo.txt", "text/plain; charset=utf-8"),
            }
            raw, fname, ctype = files_map.get(cid, (pdf_dispensa, f"demo_{cid}.pdf", "application/pdf"))
            return httpx.Response(
                200,
                content=raw,
                headers={
                    "content-type": ctype,
                    "content-disposition": f'attachment; filename="{fname}"',
                },
            )

        if path.endswith("/calendar/all"):
            cal_days = [
                {"dayDate": d(0).replace("-", ""), "dayOfWeek": today.isoweekday(), "dayStatus": "SD", "desc": ""},
                {
                    "dayDate": d(9).replace("-", ""),
                    "dayOfWeek": (today + timedelta(days=9)).isoweekday(),
                    "dayStatus": "HD",
                    "desc": "Ponte deliberato dal consiglio di istituto (prova)",
                },
                {
                    "dayDate": d(18).replace("-", ""),
                    "dayOfWeek": (today + timedelta(days=18)).isoweekday(),
                    "dayStatus": "HD",
                    "desc": "Festività patronale (prova)",
                },
            ]
            return httpx.Response(200, json={"calendar": cal_days})

        if path.endswith("/notes/all"):
            return httpx.Response(
                200,
                json={
                    "NTTE": [],
                    "NTCL": [
                        {
                            "evtId": "701",
                            "evtDate": d(-8),
                            "authorName": "FERRI MARCO",
                            "evtText": "Nota dimostrativa: ottimo lavoro di gruppo della classe 5BI in laboratorio.",
                            "readStatus": True,
                        }
                    ],
                    "NTWN": [],
                    "NTST": [],
                },
            )

        if path.endswith("/documents"):
            return httpx.Response(
                200,
                json={
                    "documents": [
                        {
                            "hash": "demo-pagella-q1",
                            "desc": "Pagella 1° quadrimestre 5BI (modalità prova)",
                            "docType": "PAG",
                            "pubDT": f"{d(-20)}T12:00:00",
                        }
                    ]
                },
            )

        if path.endswith("/schoolbooks"):
            return httpx.Response(
                200,
                json={
                    "schoolbooks": [
                        {
                            "isbn": "9780000005011",
                            "title": "Analisi matematica per il quinto anno (esempio)",
                            "authors": "G. Rossi, M. Bianchi",
                            "publisher": "Editrice Scuola Esempio",
                            "subject": "MATEMATICA",
                            "volume": "5",
                            "price": 32.50,
                            "toBuy": True,
                        },
                        {
                            "isbn": "9780000005028",
                            "title": "Basi di dati e applicazioni web (esempio)",
                            "authors": "L. Neri",
                            "publisher": "Editrice Informatica Esempio",
                            "subject": "INFORMATICA",
                            "volume": "3",
                            "price": 28.90,
                            "toBuy": True,
                        },
                        {
                            "isbn": "9780000005035",
                            "title": "Reti di calcolatori e sicurezza (esempio)",
                            "authors": "P. Conti",
                            "publisher": "Editrice Tecnica Esempio",
                            "subject": "SISTEMI E RETI",
                            "volume": "3",
                            "price": 26.00,
                            "toBuy": False,
                            "isRecommended": True,
                        },
                    ]
                },
            )

        return httpx.Response(200, json={})

    return httpx.MockTransport(handler)


def build_demo_classroom_transport(base_date: date | None = None) -> httpx.MockTransport:
    """Builds an httpx.MockTransport serving coherent fake Google Classroom responses."""
    today = base_date or now_rome().date()
    tomorrow = today + timedelta(days=1)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/v1/courses"):
            return httpx.Response(
                200,
                json={
                    "courses": [
                        {"id": "demo-c1", "name": "5BI - Informatica (prova)"},
                        {"id": "demo-c2", "name": "5BI - Sistemi e Reti (prova)"},
                    ]
                },
            )
        if path.endswith("/courses/demo-c1/courseWork"):
            return httpx.Response(
                200,
                json={
                    "courseWork": [
                        {
                            "id": "cw-1",
                            "title": "Consegna laboratorio SQL (JOIN e aggregazioni)",
                            "description": "Caricare lo script .sql con le 5 query svolte in laboratorio.",
                            "dueDate": {"year": tomorrow.year, "month": tomorrow.month, "day": tomorrow.day},
                            "dueTime": {"hours": 18, "minutes": 0},
                            "alternateLink": "https://classroom.google.com/c/demo-c1/a/cw-1",
                        }
                    ]
                },
            )
        if path.endswith("/courses/demo-c2/courseWork"):
            return httpx.Response(200, json={"courseWork": []})
        if path.endswith("/courses/demo-c1/courseWorkMaterials"):
            return httpx.Response(
                200,
                json={
                    "courseWorkMaterial": [
                        {
                            "id": "mat-1",
                            "title": "Slide normalizzazione database (prova)",
                            "updateTime": f"{(today - timedelta(days=1)).isoformat()}T14:00:00Z",
                            "alternateLink": "https://classroom.google.com/c/demo-c1/m/mat-1",
                        }
                    ]
                },
            )
        if path.endswith("/courses/demo-c2/courseWorkMaterials"):
            return httpx.Response(200, json={"courseWorkMaterial": []})
        if path.endswith("/courses/demo-c1/announcements"):
            return httpx.Response(
                200,
                json={
                    "announcements": [
                        {
                            "id": "ann-1",
                            "text": "Ricordate di portare la chiavetta USB per il laboratorio SQL di domani (modalità prova).",
                            "creationTime": f"{today.isoformat()}T09:15:00Z",
                            "alternateLink": "https://classroom.google.com/c/demo-c1/p/ann-1",
                        }
                    ]
                },
            )
        if path.endswith("/courses/demo-c2/announcements"):
            return httpx.Response(
                200,
                json={
                    "announcements": [
                        {
                            "id": "ann-2",
                            "text": "Caricata la dispensa sulle VLAN per preparare l'interrogazione (modalità prova).",
                            "creationTime": f"{(today - timedelta(days=1)).isoformat()}T16:30:00Z",
                            "alternateLink": "https://classroom.google.com/c/demo-c2/p/ann-2",
                        }
                    ]
                },
            )
        return httpx.Response(200, json={})

    return httpx.MockTransport(handler)


def format_demo_day_text(
    *,
    today_ctx: dict[str, Any],
    lessons_data: dict[str, Any],
    homework_data: dict[str, Any],
    grades_data: dict[str, Any],
    math_target: dict[str, Any],
    cli_cmd: str,
) -> str:
    """Formats the readable Italian terminal preview for `classeviva-mcp demo`."""
    today_str = today_ctx.get("today", "")
    weekday = today_ctx.get("weekday", "")
    tomorrow_str = homework_data.get("range", {}).get("start_date", "")

    lines: list[str] = [
        "================================================================",
        "  ClasseViva MCP — Prova senza account (dati inventati, 5BI)",
        "================================================================",
        f"  Oggi: {weekday} {today_str}  |  Nessuna rete, nessun portachiavi",
        "",
        "LEZIONI DI OGGI",
    ]

    lessons = lessons_data.get("lessons") or []
    if lessons:
        for ls in lessons:
            hour = ls.get("hour_position", "?")
            subj = ls.get("subject", "")
            topic = ls.get("topic", "")
            teacher = ls.get("teacher", "")
            lines.append(f"  {hour}ª ora · {subj} ({teacher})")
            lines.append(f"          {topic}")
    else:
        lines.append("  Nessuna lezione registrata oggi.")

    lines.extend(["", f"COMPITI DI DOMANI ({tomorrow_str})"])
    hw_items = homework_data.get("items") or []
    if hw_items:
        for item in hw_items:
            subj = item.get("subject") or "Generale"
            title = item.get("title", "")
            source = "Classroom" if str(item.get("source", "")).startswith("classroom") else "ClasseViva"
            lines.append(f"  - [{source}] {subj}: {title}")
    else:
        lines.append("  Nessun compito previsto per domani.")

    lines.extend(["", "MEDIA DI MATEMATICA E VOTO NECESSARIO"])
    math_grades = [
        f"{g.get('display_value') or g.get('value')} ({g.get('category') or 'voto'})"
        for g in (grades_data.get("grades") or [])
    ]
    math_avg = math_target.get("current_average")
    advice = math_target.get("advice", "")
    lines.append(f"  Voti registrati : {', '.join(math_grades)}")
    lines.append(f"  Media attuale   : {math_avg}")
    lines.append(f"  Obiettivo 6.0   : {advice}")

    lines.extend(
        [
            "",
            "----------------------------------------------------------------",
            f"  Provalo nel tuo client AI : {cli_cmd} serve --demo",
            f"  Collega il tuo account    : {cli_cmd} setup",
            "----------------------------------------------------------------",
        ]
    )
    return "\n".join(lines)


def format_demo_day_json(
    *,
    today_ctx: dict[str, Any],
    lessons_data: dict[str, Any],
    homework_data: dict[str, Any],
    grades_data: dict[str, Any],
    math_target: dict[str, Any],
) -> str:
    return json.dumps(
        {
            "demo_mode": True,
            "demo_notice": DEMO_NOTICE,
            "today": today_ctx.get("today"),
            "weekday": today_ctx.get("weekday"),
            "school_class": "5BI",
            "lessons_today": lessons_data.get("lessons", []),
            "homework_tomorrow": homework_data.get("items", []),
            "math_grades": grades_data.get("grades", []),
            "math_target": math_target,
        },
        ensure_ascii=False,
        indent=2,
    )
