// Result of uploading the gym rules, from backend/app/rag/rules.py
export interface RulesSaved {
  chunks: number; // how many pieces the PDF was cut into
  sections: string[]; // the headings found in the PDF
}
