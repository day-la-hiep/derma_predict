package vn.derma.clinical;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import vn.derma.clinical.client.IdentityClient;
import vn.derma.clinical.model.PatientFact;
import vn.derma.clinical.service.PatientFactService;

class PatientFactServiceTest {
    @Test
    void readsProfileFactsAndPreservesHistoricalClinicalEvidence() {
        IdentityClient identity = mock(IdentityClient.class);
        PatientFact symptom = new PatientFact();
        symptom.id = "old-fact"; symptom.factType = "symptom"; symptom.sourceMessageId = "message-1";
        var profile = new IdentityClient.ProfileDetail("p1", "u1", "A", "2000-01-01", "male", "self", null,
                List.of(new IdentityClient.ProfileFact("allergy-1", "allergy", "Penicillin", "phát ban", "2026-12-01T00:00:00Z")), List.of(symptom));
        when(identity.getProfiles(List.of("p1"))).thenReturn(Map.of("p1", profile));
        var service = new PatientFactService(identity);
        assertEquals(List.of(symptom), service.lesionFacts("p1"));
        var allergy = service.longTermOf(List.of("p1")).get("p1").getFirst();
        assertEquals("Penicillin", allergy.label);
        assertEquals("p1", allergy.patientProfileId);
        assertNotNull(allergy.verifiedAt);
        assertEquals(2, service.current("p1").size());
    }
}
