ALTER TABLE patient_profiles ADD COLUMN IF NOT EXISTS long_term_facts TEXT NOT NULL DEFAULT '[]';
ALTER TABLE patient_profiles ADD COLUMN IF NOT EXISTS clinical_facts TEXT NOT NULL DEFAULT '[]';
