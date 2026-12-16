import { defineConfig } from "@neon/config/v1";

const origins = process.env.CAMPUSDESK_REALTIME_ORIGINS?.split(",").map((origin) => origin.trim()).filter(Boolean);

export default defineConfig({
  preview: {
    realtime: origins?.length ? { allowedOrigins: origins } : true,
  },
});
