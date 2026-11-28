export const PLANS = {
  free: { name: "Free", price: 0, hours: 8, maxHeight: 720, watermark: true, storageDays: 7 },
  creator: { name: "Creator", price: 19, hours: 20, maxHeight: 1080, watermark: false, storageDays: 30 },
  pro: { name: "Pro", price: 39, hours: 60, maxHeight: 1080, watermark: false, storageDays: 30 },
  team: { name: "Team", price: null, hours: 200, maxHeight: 1080, watermark: false, storageDays: 30 },
} as const;
export type PlanId = keyof typeof PLANS;
