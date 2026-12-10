package vn.derma.encounter.entity;

import java.util.List;

import jakarta.persistence.AttributeConverter;
import jakarta.persistence.Converter;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.json.JsonMapper;

/** Cột danh sách id thuật ngữ (["Lesion:plaque"]) lưu dạng mảng JSON trong một cột text. */
@Converter
public class JsonListConverter implements AttributeConverter<List<String>, String> {

    private static final JsonMapper JSON = JsonMapper.builder().build();

    @Override
    public String convertToDatabaseColumn(List<String> value) {
        return JSON.writeValueAsString(value == null ? List.of() : value);
    }

    @Override
    public List<String> convertToEntityAttribute(String text) {
        return text == null || text.isBlank() ? List.of() : JSON.readValue(text, new TypeReference<List<String>>() {
        });
    }
}
