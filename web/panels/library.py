"""Study library — local PDF ingestion, inventory and embedding health."""

from __future__ import annotations

from pathlib import Path

from nicegui import ui

from app.session import SessionError
from web.bridge import Event, SessionHost, call_with_events
from web.components import (
    MetricCard,
    PageHeader,
    action_button,
    empty_state,
    info_row,
    section_heading,
)

DOC_COLUMNS = [
    {
        "name": "title",
        "label": "Document",
        "field": "title",
        "align": "left",
        "sortable": True,
    },
    {"name": "pages", "label": "Pages", "field": "pages", "align": "right"},
    {"name": "chunks", "label": "Chunks", "field": "chunks", "align": "right"},
    {"name": "path", "label": "Source", "field": "path", "align": "left"},
]


class LibraryPanel:
    """Upload / ingest / reindex, plus the document inventory."""

    def __init__(self, host: SessionHost) -> None:
        self.host = host
        self._build()

    def _build(self) -> None:
        # No per-panel Refresh — the shell owns the single global refresh.
        PageHeader(
            "Knowledge base",
            "Study library",
            "Bring your own textbooks and notes. Everything is parsed, chunked "
            "and embedded locally; only the most relevant passages ever reach a model.",
            icon="menu_book",
        )

        with ui.element("div").classes("metric-grid"):
            self.docs_metric = MetricCard(
                "Documents", "0", "No books indexed yet", icon="description", tone="violet"
            )
            self.chunks_metric = MetricCard(
                "Searchable chunks", "0", "Page-exact passages", icon="segment", tone="cyan"
            )
            self.model_metric = MetricCard(
                "Embedding model", "—", "Runs locally on CPU", icon="memory", tone="green"
            )
            self.retrieval_metric = MetricCard(
                "Retrieval", "—", "Waiting for library", icon="hub", tone="amber"
            )

        with ui.element("div").classes("split-grid"):
            with ui.element("div").classes("stack"):
                with ui.element("section").classes("surface-card"):
                    section_heading(
                        "Ingest study material",
                        "Drop a PDF or point to one on disk. Re-ingest only when the source changed.",
                    )
                    self.upload = (
                        ui.upload(
                            label="Drop a PDF here or browse files",
                            auto_upload=True,
                            on_upload=self.on_upload,
                            max_file_size=120 * 1024 * 1024,
                        )
                        # Quasar paints the uploader header with `bg-primary`
                        # via an !important utility; a transparent colour prop
                        # is the supported way to keep the dropzone quiet.
                        .props("accept=.pdf flat bordered color=transparent")
                        .classes("w-full dropzone")
                    )
                    with ui.element("div").classes("form-row").style("margin-top:12px"):
                        self.path = (
                            ui.input(
                                "PDF path",
                                placeholder=r"C:\books\circuits.pdf",
                            )
                            .props("outlined dense")
                            .classes("flex-1")
                        )
                        self.force = ui.switch("Re-ingest").classes("pb-1")
                        self.ingest_btn = action_button(
                            "Ingest PDF",
                            icon="library_add",
                            on_click=self.ingest,
                        )
                    self.progress = (
                        ui.linear_progress(value=0, show_value=False)
                        .classes("w-full")
                        .style("margin-top:12px")
                        .set_visibility(False)
                    )
                    self.note = ui.label("").classes("helper-text").style(
                        "margin-top:9px;min-height:16px"
                    )

                with ui.element("section").classes("surface-card"):
                    section_heading(
                        "Indexed documents",
                        "Only documents listed here can ground study answers.",
                    )
                    self.table_wrap = ui.element("div").classes("table-shell")
                    with self.table_wrap:
                        self.table = ui.table(
                            columns=DOC_COLUMNS,
                            rows=[],
                            row_key="title",
                            selection="single",
                            pagination=8,
                            on_select=self._on_select,
                        ).classes("data-table")
                    with ui.element("div").style("margin-top:12px"):
                        self.remove_btn = action_button(
                            "Remove selected",
                            icon="delete",
                            on_click=self.remove_document,
                            variant="danger",
                        )
                        self.remove_btn.disable()
                    self.empty_wrap = ui.element("div").set_visibility(False)
                    with self.empty_wrap:
                        empty_state(
                            icon="library_books",
                            title="Your library is empty",
                            copy="Add a textbook or your course notes above. "
                            "Citations, quizzes, tutoring and plans all draw from this collection.",
                        )
                    self.footer = ui.label("").classes("helper-text").style(
                        "margin-top:10px"
                    )

            with ui.element("div").classes("stack"):
                with ui.element("section").classes("surface-card surface-card--accent"):
                    with ui.element("div").classes("eyebrow"):
                        ui.icon("verified_user")
                        ui.label("Grounded by design")
                    ui.label("Trust the answer, inspect the source.").classes(
                        "section-title"
                    )
                    ui.label(
                        "Study answers must cite a retrieved page. The app verifies "
                        "every citation against the passages that were actually sent "
                        "to the model."
                    ).classes("page-subtitle").style("font-size:11.5px")
                    with ui.element("div").classes("stack").style(
                        "gap:10px;margin-top:16px"
                    ):
                        info_row(
                            "storage",
                            "Local parsing",
                            "PDF text, chunks and vectors stay in data/study.db.",
                        )
                        info_row(
                            "filter_alt",
                            "Top-k context",
                            "Only the strongest few passages are sent per question.",
                        )
                        info_row(
                            "fact_check",
                            "Citation verifier",
                            "Fabricated page references fail and trigger one escalation.",
                        )
                    # Reindex is unique to this panel — primary action lives here.
                    with ui.element("div").style("margin-top:16px"):
                        action_button(
                            "Reindex library",
                            icon="restart_alt",
                            on_click=self.reindex,
                            variant="secondary",
                        )

                with ui.element("section").classes("surface-card"):
                    section_heading("Index health")
                    with ui.element("div").classes("stack").style("gap:9px"):
                        self.health_docs = self._health_row("Documents", "0 docs")
                        self.health_chunks = self._health_row("Passages", "0 chunks")
                        self.health_vectors = self._health_row(
                            "Vector search", "Not initialised"
                        )
                        self.health_lexical = self._health_row(
                            "Lexical search", "Not initialised"
                        )
                    ui.label(
                        "Changing the embedding model requires a full reindex so "
                        "mixed vector spaces are never compared silently."
                    ).classes("helper-text").style("margin-top:13px")

    @staticmethod
    def _health_row(label: str, value: str) -> ui.label:
        with ui.element("div").style(
            "display:flex;align-items:center;justify-content:space-between;gap:10px;"
            "padding-bottom:8px;border-bottom:1px solid var(--app-border)"
        ):
            ui.label(label).classes("helper-text")
            result = ui.label(value).classes("chip chip--green")
        return result

    # ------------------------------------------------------------------ data

    def _on_select(self, _event) -> None:
        """Keep the destructive action in step with the table selection."""
        if self.table.selected:
            self.remove_btn.enable()
        else:
            self.remove_btn.disable()

    async def refresh(self) -> None:
        try:
            docs = await self.host.call("docs")
            stats = await self.host.call("study_stats")
        except Exception as exc:  # noqa: BLE001 - show it, do not crash the page
            self.note.set_text(f"Could not read library: {exc}")
            return

        self.table.rows = [
            {
                "title": doc["title"],
                "pages": doc["pages"],
                "chunks": doc["chunk_count"],
                "path": doc["path"],
                "doc_id": doc["id"],
            }
            for doc in docs
        ]
        self.table.update()
        self.table_wrap.set_visibility(bool(docs))
        self.empty_wrap.set_visibility(not docs)
        self.remove_btn.enable() if self.table.selected else self.remove_btn.disable()

        total_pages = sum(int(doc["pages"]) for doc in docs)
        doc_word = "document" if stats["documents"] == 1 else "documents"
        chunk_word = "chunk" if stats["chunks"] == 1 else "chunks"
        page_word = "page" if total_pages == 1 else "pages"
        self.docs_metric.set(
            f"{stats['documents']:,}",
            "Ready for grounded answers" if docs else "Add your first textbook",
        )
        self.chunks_metric.set(
            f"{stats['chunks']:,}",
            f"Across {total_pages:,} {page_word}" if docs else "Page-exact passages",
        )

        model = stats["embedding_model"] or "?"
        short_model = (
            "MiniLM · local"
            if "MiniLM" in model
            else ("Hashing fallback" if "hash" in model.lower() else model)
        )
        self.model_metric.set(
            short_model,
            f"{stats['embedding_dim'] or '?'}-dimensional vectors",
        )
        mode_bits = []
        if stats["vec"]:
            mode_bits.append("vector")
        if stats["fts"]:
            mode_bits.append("lexical")
        retrieval = " + ".join(mode_bits).title() if mode_bits else "Unavailable"
        self.retrieval_metric.set(
            retrieval,
            "Hybrid reciprocal-rank fusion" if len(mode_bits) > 1 else "Single retriever",
        )

        self.health_docs.set_text(f"{stats['documents']:,} {doc_word}")
        self.health_chunks.set_text(f"{stats['chunks']:,} {chunk_word}")
        self.health_vectors.set_text("sqlite-vec" if stats["vec"] else "Brute force")
        self.health_lexical.set_text("FTS5" if stats["fts"] else "Off")
        self.health_vectors.classes(
            remove="chip--amber", add="chip--green"
        ) if stats["vec"] else self.health_vectors.classes(
            remove="chip--green", add="chip--amber"
        )
        self.health_lexical.classes(
            remove="chip--amber", add="chip--green"
        ) if stats["fts"] else self.health_lexical.classes(
            remove="chip--green", add="chip--amber"
        )

        if docs:
            self.footer.set_text(
                f"{stats['documents']} {doc_word} · {stats['chunks']:,} searchable "
                f"{chunk_word} · {short_model} · hybrid retrieval"
            )
        else:
            self.footer.set_text(
                "No documents yet — add a textbook PDF to enable cited answers."
            )

    # ---------------------------------------------------------------- actions

    async def on_upload(self, event) -> None:
        try:
            target = Path(await self.host.call("uploads_dir")) / Path(event.file.name).name
            await event.file.save(str(target))
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Upload failed: {exc}", type="negative")
            return
        self.path.value = str(target)
        await self.ingest()

    async def ingest(self) -> None:
        path = (self.path.value or "").strip().strip('"').strip("'")
        if not path:
            ui.notify("Choose a PDF first", type="warning")
            return
        queue = self.host.bus.subscribe()
        self.ingest_btn.disable()
        self.progress.set_visibility(True)
        self.progress.value = 0.0
        self.note.set_text("Starting ingestion…")

        def handle(event: Event) -> None:
            if event.kind == "progress":
                done, total = event.data.get("done", 0), event.data.get("total", 1)
                self.progress.value = done / max(total, 1)
                self.note.set_text(f"Embedding {done}/{total} chunks…")
            elif event.kind == "status":
                self.note.set_text(event.data.get("message", ""))
            elif event.kind == "error":
                self.note.set_text(f"⚠ {event.data.get('message', '')}")

        try:
            summary = await call_with_events(
                self.host,
                queue,
                handle,
                "ingest",
                path,
                force=bool(self.force.value),
            )
        except SessionError as exc:
            ui.notify(str(exc), type="negative")
            self.note.set_text(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Ingest failed: {exc}", type="negative")
            self.note.set_text(f"Ingest failed: {exc}")
            return
        finally:
            self.host.bus.unsubscribe(queue)
            self.ingest_btn.enable()
            self.progress.set_visibility(False)

        if summary["skipped"]:
            ui.notify(
                f"Already ingested: {summary['title']} ({summary['chunks']} chunks)",
                type="info",
            )
            self.note.set_text(
                "Already in the library — enable “Re-ingest” to replace it."
            )
        else:
            ui.notify(
                f"Added {summary['title']}: {summary['pages']} pages, "
                f"{summary['chunks']} chunks",
                type="positive",
            )
            self.note.set_text(
                "Ready. Solve, Tutor, Quiz and Plan can now cite this material."
            )
            self.path.value = ""
            self.force.value = False
        await self.refresh()

    async def remove_document(self) -> None:
        selected = list(self.table.selected)
        if not selected:
            ui.notify("Select a document in the list first", type="warning")
            return
        doc_id = int(selected[0]["doc_id"])
        try:
            removed = await self.host.call("remove_document", doc_id)
        except SessionError as exc:
            ui.notify(str(exc), type="negative")
            self.table.selected = []
            self.table.update()
            self.remove_btn.disable()
            return
        except Exception as exc:  # noqa: BLE001 - show it, do not crash the page
            ui.notify(f"Remove failed: {exc}", type="negative")
            return
        ui.notify(f"Removed {removed['title']} from the library", type="positive")
        self.table.selected = []
        await self.refresh()

    async def reindex(self) -> None:
        queue = self.host.bus.subscribe()
        self.progress.set_visibility(True)
        self.progress.value = 0.0
        self.note.set_text("Re-embedding the library…")

        def handle(event: Event) -> None:
            if event.kind == "progress":
                done, total = event.data.get("done", 0), event.data.get("total", 1)
                self.progress.value = done / max(total, 1)
                self.note.set_text(f"Re-embedding {done}/{total} chunks…")
            elif event.kind == "status":
                self.note.set_text(event.data.get("message", ""))

        try:
            count = await call_with_events(self.host, queue, handle, "reindex")
        except SessionError as exc:
            ui.notify(str(exc), type="warning")
            self.note.set_text(str(exc))
            return
        finally:
            self.host.bus.unsubscribe(queue)
            self.progress.set_visibility(False)
        ui.notify(f"Reindexed {count} chunks", type="positive")
        self.note.set_text(f"Reindexed {count} chunks — retrieval is ready.")
        await self.refresh()
