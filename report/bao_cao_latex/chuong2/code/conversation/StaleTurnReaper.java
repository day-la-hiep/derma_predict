package vn.derma.conversation.service;

public class StaleTurnReaper {

    private final MessageService messages;
    private final DermaProperties properties;

    @Scheduled(fixedDelay = 60_000, initialDelay = 60_000)
    void closeStaleTurns() {
        // quét các lượt quá hạn và đóng chúng
    }
}