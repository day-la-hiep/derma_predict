    def import_values(self, content: bytes) -> dict[str, int]:
        """Nạp JSON đã có ID và mã chuẩn, giữ các mục hiện có ngoài tệp."""
        try:
            incoming = Vocabulary.model_validate_json(content)
        except ValidationError as exc:
            details = exc.errors(include_input=False, include_url=False)[:3]
            messages = [".".join(map(str, error["loc"])) + " " + error["msg"] for error in details]
            raise InvalidError("Tệp bộ thuật ngữ không hợp lệ. " + " | ".join(messages)) from None

        with self.repo.lock_vocabulary():
            values = merge_vocabulary(self.current_values(), incoming)
            validate_vocabulary(values)
            index_terms(values, [])
            self.repo.files.write_json(VOCAB_FILE, values.model_dump(mode="json"))
        return {"terms": len(values.terms), "diseases": len(values.diseases)}
