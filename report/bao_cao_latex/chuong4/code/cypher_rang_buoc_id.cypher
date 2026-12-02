CREATE CONSTRAINT presentation_id IF NOT EXISTS
FOR (n:Presentation)
REQUIRE n.id IS UNIQUE;
