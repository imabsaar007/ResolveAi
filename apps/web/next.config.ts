import type {NextConfig} from "next";
const config: NextConfig = {
  output: "standalone",
  devIndicators: false,
  experimental:{cpus:2},
  async headers(){
    const dev=process.env.NODE_ENV!=="production";
    const policy="default-src 'self'; script-src 'self' 'unsafe-inline'"+(dev?" 'unsafe-eval'":"")+"; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'"+(dev?" ws: wss:":"")+"; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'";
    return [{source:"/:path*",headers:[
      {key:"Content-Security-Policy",value:policy},
      {key:"X-Frame-Options",value:"DENY"},
      {key:"X-Content-Type-Options",value:"nosniff"},
      {key:"Referrer-Policy",value:"no-referrer"},
      {key:"Permissions-Policy",value:"camera=(), microphone=(), geolocation=()"}
    ]}];
  },
  async rewrites(){
    const target=process.env.API_INTERNAL_URL || "http://127.0.0.1:8000";
    return [{source:"/api/v1/:path*",destination:target+"/api/v1/:path*"},{source:"/api-health",destination:target+"/health"},{source:"/api-ready",destination:target+"/ready"}];
  },
};
export default config;
