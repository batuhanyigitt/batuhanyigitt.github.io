import { msg } from "./i18n";

type Link = { name: string; href: string };
export type Research = { question: string; links: Link[] }[];

/** Searches on public pages. They open in the browser of the person: nothing is read or stored here. */
export function research(polish: string, english = polish): Research {
  const pl = encodeURIComponent(polish.trim()), en = encodeURIComponent(english.trim());
  const google = (words: string) => `https://www.google.com/search?q=${encodeURIComponent(words)}`;
  return [
    { question: msg("Do people look for it?"), links: [
      { name: "Google Trends", href: `https://trends.google.com/trends/explore?geo=PL&q=${pl}` }] }, // i18n-ignore: name
    { question: msg("What does it cost elsewhere?"), links: [
      { name: "Allegro", href: `https://allegro.pl/listing?string=${pl}` }, // i18n-ignore: name
      { name: "Ceneo", href: `https://www.ceneo.pl/;szukaj-${pl.replaceAll("%20", "+")}` }, // i18n-ignore: name
      { name: "Amazon.pl", href: `https://www.amazon.pl/s?k=${pl}` }] }, // i18n-ignore: name
    { question: msg("Where can I buy it?"), links: [
      { name: msg("Wholesalers in Poland"), href: google(`hurtownia ${polish.trim()}`) },
      { name: msg("Makers in Poland"), href: google(`producent ${polish.trim()}`) },
      { name: "Alibaba", href: `https://www.alibaba.com/trade/search?SearchText=${en}` }] }, // i18n-ignore: name
    { question: msg("How do others advertise it?"), links: [
      { name: msg("Facebook and Instagram ads"), href: `https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=PL&media_type=all&search_type=keyword_unordered&q=${pl}` }] },
  ];
}
