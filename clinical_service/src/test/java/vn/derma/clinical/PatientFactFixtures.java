package vn.derma.clinical;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import java.util.*;
import vn.derma.clinical.service.PatientFactService;
import vn.derma.clinical.model.PatientFact;
final class PatientFactFixtures {
 static PatientFact fact(String id,String type,String label,String detail) {
  PatientFact f=new PatientFact();f.id=id;f.factType=type;f.label=label;f.detail=detail;f.present=true;f.origin="text";
  if(type.equals("symptom")){f.lesionId="l1";f.category=1;f.siteText="khuỷu tay";f.sourceMessageId="m1";}
  return f;
 }
 static final PatientFact ITCH=fact("f-itch","symptom","Ngứa","về đêm");
 static final PatientFact ALLERGY=fact("f-allergy","allergy","Penicillin","phát ban");
 static void stub(PatientFactService service) {
  reset(service);
  when(service.current(anyString())).thenReturn(List.of(ITCH,ALLERGY));
  when(service.lesionFacts(anyString())).thenReturn(List.of(ITCH));
  when(service.longTermOf(any())).thenAnswer(i->{Map<String,List<PatientFact>> out=new HashMap<>();
   for(String id:(Collection<String>)i.getArgument(0))out.put(id,List.of(ALLERGY));return out;});
 }
}
