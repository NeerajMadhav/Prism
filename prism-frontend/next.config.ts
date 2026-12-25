import type { NextConfig } from 'next';

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';
const wsUrl = process.env.NEXT_PUBLIC_WS_URL ?? 'ws://localhost:8000';

const isDev = process.env.NODE_ENV === 'development';

const nextConfig: NextConfig = {
  // Set by the Dockerfile only: a self-contained server. `next start` does not work with it.
  output: process.env.NEXT_OUTPUT === 'standalone' ? 'standalone' : undefined,
  poweredByHeader: false,
  turbopack: {
    rules: {
      '*.css': {
        loaders: ['@tailwindcss/turbopack'],
      },
    },
  },
  images: {
    remotePatterns: [
      {
        protocol: 'https',
        hostname: 'lh3.googleusercontent.com',
      },
    ],
  },
  async redirects() {
    return [
      { source: '/virtual-tags', destination: '/allocation', permanent: true },
      { source: '/settings/api-keys', destination: '/settings/integrations', permanent: true },
      { source: '/settings/webhooks', destination: '/settings/integrations', permanent: true },
    ];
  },
  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination: `${apiUrl}/:path*`,
      },
    ];
  },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
          ...(isDev
            ? []
            : [{ key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains' }]),
          {
            key: 'Content-Security-Policy',
            value: [
              "default-src 'self'",
              // The development server needs eval; the built app does not.
              `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ''}`,
              "style-src 'self' 'unsafe-inline'",
              `connect-src 'self' ${apiUrl} ${wsUrl} ${wsUrl.replace('ws', 'http')}`,
              "img-src 'self' data: https://lh3.googleusercontent.com",
              "font-src 'self' data:",
              "object-src 'none'",
              "base-uri 'self'",
              "form-action 'self'",
              "frame-ancestors 'none'",
            ].join('; '),
          },
        ],
      },
    ];
  },
};

export default nextConfig;
