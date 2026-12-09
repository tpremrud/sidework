import "./study.css";

export const metadata = {
  title: "Room for a sofa",
  description: "A product search study with two layouts.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
