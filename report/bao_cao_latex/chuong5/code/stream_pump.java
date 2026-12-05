            while (open.get()) {
                List<MapRecord<String, Object, Object>> records = redis.opsForStream().read(
                        StreamReadOptions.empty().block(BLOCK).count(100), StreamOffset.create(key, ReadOffset.from(lastId)));
                if (records == null || records.isEmpty()) {
                    if (++idleReads % HEARTBEAT_EVERY_IDLE_READS == 0) {
                        emitter.send(SseEmitter.event().comment("ping"));
                    }
                    continue;
                }
                idleReads = 0;
                for (MapRecord<String, Object, Object> record : records) {
                    lastId = record.getId().getValue();
                    String event = String.valueOf(record.getValue().get("event"));
                    emitter.send(SseEmitter.event().id(lastId).data(event));
                }
            }
