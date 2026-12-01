import type { Metadata } from "next";
import { Nunito_Sans, Geist_Mono } from "next/font/google";
import "./globals.css";
import { runtimeEnvScript } from "@/lib/runtime-env";

export const dynamic = "force-dynamic";

const nunito = Nunito_Sans({
  variable: "--font-nunito",
  weight: ["400", "500", "600", "700", "800"],
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Marechal — Your guide through the data",
  description: "Accurate knowledge search that scales. Your guide through the data.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      data-scroll-behavior="smooth"
      className={`${nunito.variable} ${geistMono.variable} h-full antialiased`}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: runtimeEnvScript() }} />
      </head>
      <body suppressHydrationWarning className="min-h-full bg-canvas text-ink">
        {children}
      </body>
    </html>
  );
}
