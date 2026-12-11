import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Booking Agent",
  description: "Book clinic appointments and flower orders by chatting with an AI agent.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
