# Phần state giữ lại giữa các lượt (`ChatState.diag`).
DIAG_KEYS = ("facts", "facts_upto", "cnn_scores", "patient_presentations", "asked", "decision", "question", "pending_link")
# ...
        saved_diag: dict[str, Any] = {"version": version}
        for key in diag_keys:
            if key in final:
                saved_diag[key] = final[key]
        return {"messages": build_message_changes(before, final["messages"]), "diag": saved_diag}
