const DISCRIMINATOR_LENGTH = 5;
const DISCRIMINATOR_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789";

const MAX_NAME_LENGTH = 63;
const MAX_SLUG_LENGTH = MAX_NAME_LENGTH - DISCRIMINATOR_LENGTH - 1;

export function slugifyTitle(title: string): string {
  return (
    title
      .normalize("NFKD")
      .replace(/[̀-ͯ]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, MAX_SLUG_LENGTH)
      .replace(/-+$/g, "")
  );
}

function discriminator(): string {
  const bytes = new Uint8Array(DISCRIMINATOR_LENGTH);
  crypto.getRandomValues(bytes);
  return Array.from(
    bytes,
    (byte) => DISCRIMINATOR_ALPHABET[byte % DISCRIMINATOR_ALPHABET.length],
  ).join("");
}

export function collectionNameFrom(title: string): string | null {
  const slug = slugifyTitle(title);
  if (slug === "") return null;
  return `${slug}-${discriminator()}`;
}

export function isValidCollectionName(name: string): boolean {
  return /^[a-z0-9][a-z0-9_-]{0,62}$/.test(name);
}
