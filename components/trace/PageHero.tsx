export function PageHero({ kicker, title, lede }: { kicker: string; title: React.ReactNode; lede: string }) {
  return (
    <div className="page-hero">
      <div className="page-hero-inner">
        <p className="page-kicker">{kicker}</p>
        <h1>{title}</h1>
        <p className="page-lede">{lede}</p>
      </div>
    </div>
  );
}
