package vn.derma.encounter.entity;

import java.util.Map;

import jakarta.persistence.AttributeConverter;
import jakarta.persistence.Converter;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.json.JsonMapper;

/** Ghi chú theo từng vùng của tổn thương ({"BodySite:face": {"detail": ...}}): khoá là vùng nên giữ nguyên JSON. */
@Converter
public class JsonMapConverter implements AttributeConverter<Map<String, Object>, String> {

    private static final JsonMapper JSON = JsonMapper.builder().build();

    @Override
    public String convertToDatabaseColumn(Map<String, Object> value) {
        return JSON.writeValueAsString(value == null ? Map.of() : value);
    }

    @Override
    public Map<String, Object> convertToEntityAttribute(String text) {
        return text == null || text.isBlank() ? Map.of() : JSON.readValue(text, new TypeReference<Map<String, Object>>() {
        });
    }
}
