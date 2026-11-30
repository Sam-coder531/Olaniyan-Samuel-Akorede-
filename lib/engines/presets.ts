import {
  AdjustedWinnerInput,
  ChoreBalanceInput,
  KnasterInput,
  QuadraticConsensusInput,
  RentHarmonyInput,
} from "./types";

export const RENT_PRESETS: { label: string; subtitle: string; data: RentHarmonyInput }[] = [
  {
    label: "3 Roommates · City Loft",
    subtitle: "Master balcony, sunlit middle room, compact studio den ($3,600/mo)",
    data: {
      totalRent: 3600,
      currency: "$",
      people: ["Amara", "David", "Mei"],
      rooms: ["Master Suite + Balcony", "Sunlit Corner Room", "Cozy Quiet Den"],
      valuations: [
        [1650, 1200, 750],
        [1400, 1300, 900],
        [1200, 1150, 1250],
      ],
    },
  },
  {
    label: "4 Friends · Lagos Duplex",
    subtitle: "Penthouse ensuite, garden view, terrace room, guest room (₦800k/mo)",
    data: {
      totalRent: 800000,
      currency: "₦",
      people: ["Tunde", "Zainab", "Chidi", "Kemi"],
      rooms: ["Penthouse Ensuite", "Garden View", "Terrace Room", "Compact Study"],
      valuations: [
        [300000, 210000, 170000, 120000],
        [240000, 260000, 180000, 120000],
        [220000, 190000, 240000, 150000],
        [180000, 185000, 195000, 240000],
      ],
    },
  },
  {
    label: "2 Founders · Shared Office",
    subtitle: "Glass corner office vs open studio desk ($2,400/mo)",
    data: {
      totalRent: 2400,
      currency: "$",
      people: ["Elena", "Marcus"],
      rooms: ["Corner Glass Office", "Open Studio Desk"],
      valuations: [
        [1650, 750],
        [1350, 1050],
      ],
    },
  },
];

export const ASSETS_PRESETS: {
  label: string;
  subtitle: string;
  data: AdjustedWinnerInput;
}[] = [
  {
    label: "Startup Co-Founder Split",
    subtitle: "Cleanly divide IP, domains, client roster, treasury & hardware",
    data: {
      partyA: "Samuel",
      partyB: "Nadia",
      items: [
        { id: "ip", name: "Core Codebase & Patent", a: 38, b: 20 },
        { id: "brand", name: "Brand, Domain & Socials", a: 14, b: 30 },
        { id: "clients", name: "Enterprise Client Contracts", a: 22, b: 28 },
        { id: "treasury", name: "Cash Treasury Reserve", a: 18, b: 14 },
        { id: "studio", name: "Office Lease & Equipment", a: 8, b: 8 },
      ],
    },
  },
  {
    label: "Amicable Divorce Assets",
    subtitle: "Home equity, vacation cabin, investments, car & art collection",
    data: {
      partyA: "Jordan",
      partyB: "Priya",
      items: [
        { id: "home", name: "Family Home Equity", a: 40, b: 28 },
        { id: "cabin", name: "Lakeside Cabin", a: 12, b: 26 },
        { id: "index", name: "Index Fund Portfolio", a: 24, b: 22 },
        { id: "ev", name: "Electric SUV", a: 14, b: 8 },
        { id: "art", name: "Art & Vinyl Collection", a: 10, b: 16 },
      ],
    },
  },
  {
    label: "Creative Band Split",
    subtitle: "Master recordings, touring van, synth rig & publishing rights",
    data: {
      partyA: "Leo",
      partyB: "Sora",
      items: [
        { id: "masters", name: "Catalog Master Rights", a: 35, b: 25 },
        { id: "synths", name: "Analog Synth & Studio Rig", a: 30, b: 15 },
        { id: "van", name: "Touring Van & PA System", a: 10, b: 28 },
        { id: "merch", name: "Brand Name & Merch Store", a: 15, b: 22 },
        { id: "royalties", name: "Streaming Royalty Escrow", a: 10, b: 10 },
      ],
    },
  },
];

export const KNASTER_PRESETS: {
  label: string;
  subtitle: string;
  data: KnasterInput;
}[] = [
  {
    label: "4 Siblings · Family Estate",
    subtitle: "House, classic car, coastal plot & heirloom library",
    data: {
      currency: "$",
      people: ["Ada", "Bola", "Caleb", "Dara"],
      items: [
        "Family Home",
        "Classic Mercedes",
        "Coastal Land Plot",
        "Art & Rare Library",
      ],
      bids: [
        [420000, 35000, 110000, 25000],
        [360000, 52000, 145000, 20000],
        [380000, 40000, 185000, 30000],
        [350000, 38000, 120000, 68000],
      ],
    },
  },
  {
    label: "3 Partners · Agency Exit",
    subtitle: "Divide agency brand, SaaS tool, and studio building cleanly",
    data: {
      currency: "$",
      people: ["Kai", "Rina", "Omar"],
      items: ["Design Agency Brand", "Internal SaaS Product", "Studio Loft"],
      bids: [
        [240000, 160000, 310000],
        [180000, 290000, 280000],
        [195000, 175000, 385000],
      ],
    },
  },
];

export const CHORE_PRESETS: {
  label: string;
  subtitle: string;
  data: ChoreBalanceInput;
}[] = [
  {
    label: "2 Partners · Weekly Home",
    subtitle: "Dishes, cooking, bathrooms, laundry, groceries & floors",
    data: {
      people: ["Alex", "Maya"],
      chores: [
        { id: "cook", name: "Weeknight Cooking" },
        { id: "dishes", name: "Dishes & Kitchen Reset" },
        { id: "bath", name: "Bathroom Deep Clean" },
        { id: "laundry", name: "Laundry & Folding" },
        { id: "shop", name: "Groceries & Errands" },
        { id: "floors", name: "Vacuum & Mopping" },
      ],
      dread: [
        [8, 28, 30, 16, 10, 8],
        [26, 10, 14, 8, 22, 20],
      ],
      allowFractional: true,
    },
  },
  {
    label: "3 Engineers · Team Duties",
    subtitle: "On-call pager, bug triage, release captain, docs & PR reviews",
    data: {
      people: ["Sam", "Lin", "Mateo"],
      chores: [
        { id: "oncall", name: "Weekend On-Call" },
        { id: "triage", name: "Issue & Bug Triage" },
        { id: "release", name: "Release & Deploy Lead" },
        { id: "docs", name: "Documentation & Changelog" },
        { id: "deps", name: "Dependency & Security Patching" },
        { id: "demo", name: "Stakeholder Demo Prep" },
      ],
      dread: [
        [34, 14, 10, 20, 12, 10],
        [18, 24, 22, 8, 12, 16],
        [16, 12, 14, 24, 24, 10],
      ],
      allowFractional: true,
    },
  },
];

export const CONSENSUS_PRESETS: {
  label: string;
  subtitle: string;
  data: QuadraticConsensusInput;
}[] = [
  {
    label: "Community $50k Grant Pool",
    subtitle: "Watch Quadratic Voting protect urgent needs from mild majorities",
    data: {
      budgetPerVoter: 100,
      totalPoolBudget: 50000,
      currency: "$",
      voters: ["Aisha", "Ben", "Chloe", "Dev", "Efe"],
      proposals: [
        {
          id: "solar",
          name: "Solar Microgrid Backup",
          description: "24/7 clean power for the clinic and community hub",
        },
        {
          id: "park",
          name: "Park Bench & Lighting Upgrade",
          description: "New LED lamps and seating along the walkway",
        },
        {
          id: "water",
          name: "Clean Water Filtration Station",
          description: "High-capacity community borehole & UV purifier",
        },
        {
          id: "lab",
          name: "Youth Coding & Makers Lab",
          description: "20 laptops, fiber internet & weekend mentors",
        },
        {
          id: "fest",
          name: "Annual Street Festival",
          description: "Live music stage, food stalls & local art fair",
        },
      ],
      votes: [
        [6, 1, 7, 3, -2], // 36+1+49+9+4 = 99
        [5, 2, 7, 4, -2], // 25+4+49+16+4 = 98
        [-1, 5, 2, 6, 5], // 1+25+4+36+25 = 91
        [2, 5, -1, 5, 6], // 4+25+1+25+36 = 91
        [1, 5, 2, 5, 6],  // 1+25+4+25+36 = 91
      ],
    },
  },
  {
    label: "Product Roadmap · Q1 Sprint",
    subtitle: "5 stakeholders allocate 100 voice credits across 5 features",
    data: {
      budgetPerVoter: 100,
      totalPoolBudget: 100,
      currency: "%",
      voters: ["Founder", "Eng Lead", "Design", "Support", "Growth"],
      proposals: [
        {
          id: "offline",
          name: "Offline-First Sync Engine",
          description: "Zero data loss on flaky mobile connections",
        },
        {
          id: "perf",
          name: "2x Speed & Latency Overhaul",
          description: "Sub-100ms interactions across core flows",
        },
        {
          id: "mobile",
          name: "Native Mobile App",
          description: "iOS & Android companion experience",
        },
        {
          id: "dark",
          name: "Custom Themes & Branding",
          description: "White-label workspaces for enterprise teams",
        },
        {
          id: "api",
          name: "Public Webhooks & Open API",
          description: "Let customers automate workflows directly",
        },
      ],
      votes: [
        [5, 6, 4, 2, 4], // 25+36+16+4+16 = 97
        [6, 7, -2, -2, 2], // 36+49+4+4+4 = 97
        [3, 5, 6, 5, -1], // 9+25+36+25+1 = 96
        [7, 5, 2, -2, 4], // 49+25+4+4+16 = 98
        [-1, 3, 7, 5, 4], // 1+9+49+25+16 = 100
      ],
    },
  },
];
