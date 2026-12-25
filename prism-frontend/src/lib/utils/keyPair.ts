/**
 * PRISM FinOps — key pair for providers that sign requests, generated in the browser.
 *
 * Why here: the user only pastes the public half into the provider. The private half goes straight
 * into the connect form, so nobody has to run OpenSSL or email a key around.
 */

export interface KeyPair {
  /** PKCS#8 PEM, sent to PRISM and stored encrypted. */
  privateKey: string;
  /** Base64 without PEM headers, the form `ALTER USER … SET RSA_PUBLIC_KEY` expects. */
  publicKey: string;
  /** The same key with PEM headers, as Oracle expects it. */
  publicKeyPem: string;
}

function toBase64(buffer: ArrayBuffer): string {
  return btoa(Array.from(new Uint8Array(buffer), (byte) => String.fromCharCode(byte)).join(''));
}

function toPem(label: string, der: ArrayBuffer): string {
  const lines = toBase64(der).match(/.{1,64}/g) ?? [];
  return [`-----BEGIN ${label}-----`, ...lines, `-----END ${label}-----`].join('\n');
}

/** Browsers only offer key generation on HTTPS pages and on localhost. */
export function canGenerateKeyPair(): boolean {
  return typeof crypto !== 'undefined' && Boolean(crypto.subtle);
}

export async function generateKeyPair(): Promise<KeyPair> {
  const pair = await crypto.subtle.generateKey(
    {
      name: 'RSASSA-PKCS1-v1_5',
      modulusLength: 2048,
      publicExponent: new Uint8Array([1, 0, 1]),
      hash: 'SHA-256',
    },
    true,
    ['sign', 'verify'],
  );
  const [privateDer, publicDer] = await Promise.all([
    crypto.subtle.exportKey('pkcs8', pair.privateKey),
    crypto.subtle.exportKey('spki', pair.publicKey),
  ]);
  return {
    privateKey: toPem('PRIVATE KEY', privateDer),
    publicKey: toBase64(publicDer),
    publicKeyPem: toPem('PUBLIC KEY', publicDer),
  };
}
