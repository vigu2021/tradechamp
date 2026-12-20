import { defineConfig } from "orval";

export default defineConfig({
  tradechamp: {
    input: { target: "../backend/openapi.json" },
    output: {
      schemas: {
        path: "lib/api/generated",
        type: "zod",
        splitByTags: true,
      },
      namingConvention: "kebab-case",
      clean: true,
    },
  },
});
