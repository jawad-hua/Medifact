/** @type {import('next').NextConfig} */
const backend = process.env.BACKEND_URL || "http://localhost:8000";
const isVercel = Boolean(process.env.VERCEL);

const nextConfig = {
  reactStrictMode: true,
  async rewrites() {
    if (isVercel) return [];
    return [
      { source: "/api/:path*", destination: `${backend}/api/:path*` },
    ];
  },
};

export default nextConfig;
