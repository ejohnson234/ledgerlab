import tailwindcss from "@tailwindcss/vite";
export default {
  plugins: [tailwindcss()],
  server: {
    proxy: { "/api": process.env.API_TARGET || "http://localhost:8000" },
  },
};
