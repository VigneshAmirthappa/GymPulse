// The rules PDF in use; both are null for rules saved before the name was kept
export interface RulesFile {
  file_name: string | null;
  uploaded_at: string | null;
}

// Result of uploading the gym rules, from backend/app/rag/rules.py
export interface RulesSaved {
  chunks: number; // how many pieces the PDF was cut into
  sections: string[]; // the headings found in the PDF
}
