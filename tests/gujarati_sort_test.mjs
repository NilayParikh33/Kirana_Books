// Unit check for Gujarati varnamala sort (run: node /app/tests/gujarati_sort_test.mjs)
import { readFileSync } from "fs";
const src = readFileSync("/app/frontend/src/lib/gujaratiSort.js", "utf8").replace("export const", "const") + "\nexport { sortGujarati };";
const { sortGujarati } = await import("data:text/javascript," + encodeURIComponent(src));
const names = ["કૌ", "કો", "કૈ", "કે", "કૂ", "કુ", "કી", "કિ", "કા", "ક", "જ્ઞાન", "ક્ષમા", "હળદર", "ળ", "ઔ", "અજમો", "આદુ", "ખાંડ", "ગોળ", "ઘઉંનો લોટ", "ઘી", "ચા પાવડર", "કાજુ"];
const items = names.map((n, i) => ({ id: i, name_gu: n, name_en: "x" }));
items.push({ id: 100, name_gu: "", name_en: "Zebra Soap" }, { id: 101, name_gu: "", name_en: "apple" }, { id: 102, name_gu: null, name_en: "Mango" });
const out = sortGujarati(items).map((i) => i.name_gu || i.name_en);
console.log(out.join(" | "));
const expected = ["અજમો","આદુ","ઔ","ક","કા","કાજુ","કિ","કી","કુ","કૂ","કે","કૈ","કો","કૌ","ખાંડ","ગોળ","ઘઉંનો લોટ","ઘી","ચા પાવડર","હળદર","ળ","ક્ષમા","જ્ઞાન","apple","Mango","Zebra Soap"];
console.log(JSON.stringify(out) === JSON.stringify(expected) ? "PASS" : "FAIL expected: " + expected.join(" | "));
