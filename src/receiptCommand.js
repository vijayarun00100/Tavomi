const receiptWord = /receipts?|ரசீத|रसीद/iu;
const openWord = /\b(?:read|open|show)\b|திற|காட்டு|படி|खोल|दिखा|पढ़/iu;
const categories = [
  ["repair", /repair|பழுது|ரிப்பேர்|मरम्मत/iu],
  ["gold", /gold|scheme|தங்க|சீட்டு|सोना|सोने|स्कीम/iu],
  ["insurance", /insurance|காப்பீடு|बीमा/iu],
];
const months = [
  /january|ஜனவரி|जनवरी/i, /february|பிப்ரவரி|फ़?रवरी/i,
  /march|மார்ச்|मार्च/i, /april|ஏப்ரல்|अप्रैल/i, /\bmay\b|மே மாத|मई/i,
  /june|ஜூன்|जून/i, /july|ஜூலை|जुलाई/i, /august|ஆகஸ்ட்|अगस्त/i,
  /september|செப்டம்பர்|सितंबर/i, /october|அக்டோபர்|अक्टूबर/i,
  /november|நவம்பர்|नवंबर/i, /december|டிசம்பர்|दिसंबर/i,
];

// Resolve only against receipts actually linked to transactions in the active case.
export function receiptCommand(question, state) {
  if (!receiptWord.test(question) || !openWord.test(question)) return null;
  if (/\b(?:and|total|how much|amount|sum|match|missing|needs?|proof|payments?)\b|எவ்வளவு|இல்லை|தேட|காணவில்லை|कितना|गायब|नहीं|खोज/iu.test(question)) return null;
  const category = categories.find(([,pattern]) => pattern.test(question))?.[0];
  const monthIndex = months.findIndex(pattern => pattern.test(question));
  const docs = new Map(state.documents.map(doc => [doc.id,doc]));
  const found = new Map();
  for (const row of state.transactions) {
    if (category && row.category !== category) continue;
    if (monthIndex >= 0 && Number(row.date?.slice(5,7)) !== monthIndex + 1) continue;
    for (const source of row.evidence || []) {
      const doc = docs.get(source.documentId);
      if (doc && (doc.recordType === "receipt" || receiptWord.test(doc.name) || doc.kind === "receipt")) {
        found.set(doc.id, {doc,locator:source.locator});
      }
    }
  }
  return [...found.values()];
}
