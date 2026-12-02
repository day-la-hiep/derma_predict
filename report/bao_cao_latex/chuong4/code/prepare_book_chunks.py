    async def run_ingest(self, run: StageRunState) -> dict[str, Any]:
        files, ext = run.files, run.profile.extraction
        # ...
        pdf = await asyncio.to_thread(run.get_pdf)
        rows, figures, summary = await step1_ingest.extract_pages(
            pdf, ext, self.make_pdf_converter(run, pdf), document_id=run.document_id, pages_opt=run.options.get("pages"),
            on_progress=run.progress, on_log=run.log,
        )
        files.write_jsonl("pages.jsonl", [r.model_dump() for r in rows])
        # ...
        return summary

    def run_toc(self, run: StageRunState) -> dict[str, Any]:
        text = run.files.get_text(OUTLINE_FILE)
        if text is None:
            raise StageError("Chưa upload outline cây mục của sách — hãy upload file outline (.md) rồi chạy lại bước Mục lục.")
        auto = step2_toc.read_outline(self.read_pages(run), text)
        run.files.write_json("toc.auto.json", auto.model_dump())
        return self.reapply_toc(run)
    # ...
    def run_chunks(self, run: StageRunState) -> dict[str, Any]:
        files = run.files
        all_rows = self.read_pages(run)
        # ...
        doc = self.build_toc_file(run, all_rows, max(r.page for r in rows))  # dữ liệu trang có thể mới hơn lần duyệt mục lục
        chunks, review, summary = step3_chunks.cut_chunks(
            doc, rows, run.profile.chunking, document_id=run.document_id, document_title=self._repo.get_title(run.document_id),
            figure_pages=[(f["figure_id"], f["page"]) for f in files.read_json("figures.json", []) or []], on_progress=run.progress,
        )
        files.write_jsonl("chunks.jsonl", [c.model_dump() for c in chunks])
        files.write_json("review/chunks.json", review)
        return summary
