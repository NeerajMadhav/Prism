/** PRISM FinOps — reading a picture the user picked. The server checks it again. */

export const LOGO_TYPES = ['image/png', 'image/jpeg'];
export const MAX_LOGO_BYTES = 500_000;

/** Why a file cannot be a logo, or null when it can. */
export function logoProblem(file: Pick<File, 'type' | 'size'>): string | null {
  if (!LOGO_TYPES.includes(file.type)) return 'Choose a PNG or JPEG picture.';
  if (file.size > MAX_LOGO_BYTES) return 'The logo must be smaller than 500 KB.';
  return null;
}

export function readDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error ?? new Error('The file could not be read'));
    reader.readAsDataURL(file);
  });
}
