import { translateText } from "./i18n.js";

const countryCodes = `
  AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ
  CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO
  FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE
  JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO
  MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW
  PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM
  TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW
`;

export function populateCountryOptions(select, language) {
  const selectedCountry = select.value;
  const englishNames = new Intl.DisplayNames(["en"], { type: "region" });
  const localizedNames = new Intl.DisplayNames([language, "en"], { type: "region" });
  const collator = new Intl.Collator(language);
  const countries = countryCodes
    .trim()
    .split(/\s+/)
    .map((code) => ({
      value: englishNames.of(code),
      label: localizedNames.of(code),
    }))
    .sort((left, right) => collator.compare(left.label, right.label));

  select.replaceChildren(new Option(translateText("Select a country"), ""));
  for (const country of countries) {
    select.add(new Option(country.label, country.value));
  }
  if (selectedCountry && !countries.some((country) => country.value === selectedCountry)) {
    select.add(new Option(`${selectedCountry} (saved value)`, selectedCountry));
  }
  select.value = selectedCountry;
}
