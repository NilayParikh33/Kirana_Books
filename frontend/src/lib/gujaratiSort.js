// Gujarati dictionary (varnamala) ordering for item names.
const VOWELS = "અઆઇઈઉઊઋઍએઐઑઓઔ";
const CONSONANTS = "કખગઘઙચછજઝઞટઠડઢણતથદધનપફબભમયરલવશષસહળ";
const SIGNS = { "ા": 2, "િ": 3, "ી": 4, "ુ": 5, "ૂ": 6, "ૃ": 7, "ૅ": 8, "ે": 9, "ૈ": 10, "ૉ": 11, "ો": 12, "ૌ": 13, "્": 14 };
const VOWEL_RANK = { "અ": 1, "આ": 2, "ઇ": 3, "ઈ": 4, "ઉ": 5, "ઊ": 6, "ઋ": 7, "ઍ": 8, "એ": 9, "ઐ": 10, "ઑ": 11, "ઓ": 12, "ઔ": 13 };
const NASAL = { "ઁ": 1, "ં": 1, "ઃ": 2 };
const KSH = CONSONANTS.length + 1;
const GNY = CONSONANTS.length + 2;

const isGujarati = (s) => !!s && (VOWELS.includes(s[0]) || CONSONANTS.includes(s[0]));

const aksharaKey = (s) => {
  const out = [];
  let i = 0;
  while (i < s.length) {
    const ch = s[i];
    let c, v;
    if (VOWEL_RANK[ch]) { c = 0; v = VOWEL_RANK[ch]; i += 1; }
    else if (CONSONANTS.includes(ch)) {
      if (ch === "ક" && s[i + 1] === "્" && s[i + 2] === "ષ") { c = KSH; i += 3; }
      else if (ch === "જ" && s[i + 1] === "્" && s[i + 2] === "ઞ") { c = GNY; i += 3; }
      else { c = CONSONANTS.indexOf(ch) + 1; i += 1; }
      v = SIGNS[s[i]] || 1;
      if (SIGNS[s[i]]) i += 1;
    } else { i += 1; continue; }
    const n = NASAL[s[i]] || 0;
    if (n) i += 1;
    out.push(c * 10000 + v * 10 + n);
  }
  return out;
};

const cmpArr = (a, b) => {
  for (let i = 0; i < Math.min(a.length, b.length); i++) if (a[i] !== b[i]) return a[i] - b[i];
  return a.length - b.length;
};

export const sortGujarati = (items) => {
  const keyed = items.map((it, idx) => {
    const gu = (it.name_gu || "").trim();
    return { it, idx, guj: isGujarati(gu), key: isGujarati(gu) ? aksharaKey(gu) : null, en: (it.name_en || "").toLowerCase() };
  });
  keyed.sort((a, b) => {
    if (a.guj !== b.guj) return a.guj ? -1 : 1;
    const r = a.guj ? cmpArr(a.key, b.key) : a.en.localeCompare(b.en);
    return r || a.idx - b.idx;
  });
  return keyed.map((k) => k.it);
};
