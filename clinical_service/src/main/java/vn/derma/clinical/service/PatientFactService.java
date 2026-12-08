package vn.derma.clinical.service;

import java.util.*;
import org.springframework.stereotype.Service;
import lombok.AllArgsConstructor;
import vn.derma.clinical.client.IdentityClient;
import vn.derma.clinical.model.PatientFact;

/** Hồ sơ giữ dữ kiện dài hạn; clinical chụp snapshot khi bác sĩ chốt báo cáo. */
@Service
@AllArgsConstructor
public class PatientFactService {
    private final IdentityClient identity;

    public List<PatientFact> current(String profileId) {
        var profile = identity.getProfiles(List.of(profileId)).get(profileId);
        if (profile == null) return List.of();
        List<PatientFact> result = new ArrayList<>(profile.clinicalFacts());
        result.addAll(longTerm(profile));
        return result;
    }

    public List<PatientFact> lesionFacts(String profileId) {
        return current(profileId).stream().filter(f -> !f.isLongTerm()).toList();
    }

    public Map<String, List<PatientFact>> longTermOf(Collection<String> profileIds) {
        Map<String, List<PatientFact>> result = new HashMap<>();
        identity.getProfiles(profileIds).forEach((id, profile) -> result.put(id, longTerm(profile)));
        return result;
    }

    private List<PatientFact> longTerm(IdentityClient.ProfileDetail profile) {
        return profile.longTermFacts().stream().map(value -> {
            PatientFact fact = new PatientFact();
            fact.id = value.id();
            fact.patientProfileId = profile.id();
            fact.factType = value.factType();
            fact.label = value.label();
            fact.detail = value.detail();
            fact.present = true;
            fact.origin = "text";
            fact.verifiedAt = value.verifiedAt() == null ? null : java.time.Instant.parse(value.verifiedAt());
            return fact;
        }).toList();
    }
}
