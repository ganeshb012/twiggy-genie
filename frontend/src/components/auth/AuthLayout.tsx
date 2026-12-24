import type { ReactNode } from "react";
import { ShieldCheck, SlidersHorizontal, UtensilsCrossed } from "lucide-react";
import { BrandMark } from "../ui/BrandMark";

interface AuthLayoutProps {
  title: string;
  subtitle: string;
  children: ReactNode;
  footer: ReactNode;
}

const principles = [
  {
    icon: ShieldCheck,
    title: "Dietary and allergen guardrails",
    description: "Every recommendation respects your saved diet and exclusions.",
  },
  {
    icon: SlidersHorizontal,
    title: "Transparent budget control",
    description: "Set a default limit and approve any changes before placing orders.",
  },
  {
    icon: UtensilsCrossed,
    title: "Explicit order confirmation",
    description: "Nothing is placed automatically. Every order waits for your review.",
  },
];

export function AuthLayout({ title, subtitle, children, footer }: AuthLayoutProps) {
  return (
    <div className="min-h-screen w-full overflow-x-clip bg-canvas flex flex-col lg:flex-row">
      {/* Left editorial brand column */}
      <aside className="hidden lg:flex lg:w-[44%] xl:w-[42%] bg-ivory border-r border-border flex-col justify-between p-12 xl:p-16">
        <div>
          <BrandMark />
        </div>

        <div className="max-w-[400px] space-y-8">
          <div className="space-y-4">
            <h1 className="font-serif text-[34px] xl:text-[38px] leading-[1.18] tracking-[-0.02em] text-ink font-normal">
              A calmer way to order food that fits your preferences.
            </h1>
            <p className="text-[15px] leading-6 text-ink-secondary">
              Twiggy Genie pairs conversational search with strict dietary, allergen,
              and budget safeguards — built around real restaurant menus.
            </p>
          </div>

          <div className="border-t border-border pt-7 space-y-5">
            {principles.map(({ icon: Icon, title: itemTitle, description }) => (
              <div key={itemTitle} className="flex items-start gap-3">
                <div className="h-8 w-8 rounded-md bg-canvas border border-border flex items-center justify-center text-forest shrink-0 mt-0.5">
                  <Icon className="h-4 w-4" strokeWidth={1.6} aria-hidden="true" />
                </div>
                <div>
                  <p className="text-[13.5px] font-medium text-ink leading-5">
                    {itemTitle}
                  </p>
                  <p className="text-[13px] text-ink-secondary leading-5">
                    {description}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>

        <p className="text-[12px] text-ink-tertiary">
          Bengaluru · Chennai · Delhi · Hyderabad · Mumbai · Pune
        </p>
      </aside>

      {/* Right form column */}
      <main className="flex-1 flex flex-col justify-center px-5 py-8 sm:px-10 lg:px-14 xl:px-20">
        <div className="w-full max-w-[420px] mx-auto">
          <div className="lg:hidden mb-8">
            <BrandMark />
          </div>

          <div className="mb-7 space-y-1.5">
            <h2 className="text-[24px] font-medium tracking-[-0.02em] text-ink leading-8">
              {title}
            </h2>
            <p className="text-[14px] text-ink-secondary leading-5">{subtitle}</p>
          </div>

          {children}

          <div className="mt-6 pt-5 border-t border-border text-[13.5px] text-ink-secondary">
            {footer}
          </div>
        </div>
      </main>
    </div>
  );
}
