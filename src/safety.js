import directory from '../shared/safety.json';
export const supportContacts = directory.contacts;
export function isUrgent(value = '') {
  const words = String(value).normalize('NFKC').toLowerCase().replace(/['’]/g, '');
  return directory.urgent.some(phrase => words.includes(phrase));
}

export function wantsSupport(value = '') {
  const words = String(value).normalize('NFKC').toLowerCase().replace(/['’]/g, '');
  return directory.low.some(phrase => words.includes(phrase));
}
