import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Tradechamp",
  description: "Trading signals and portfolio tracker",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
