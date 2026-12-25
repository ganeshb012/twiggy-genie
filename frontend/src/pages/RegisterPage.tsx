import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Eye, EyeOff } from "lucide-react";
import { AuthLayout } from "../components/auth/AuthLayout";
import { Alert } from "../components/ui/Alert";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { Select } from "../components/ui/Select";
import { useAuth } from "../context/AuthContext";
import { ApiError } from "../lib/apiClient";
import { getSafeRedirectPath, parseBudgetInput } from "../lib/formInputs";
import {
  SUPPORTED_ALLERGENS,
  SUPPORTED_CITIES,
  SUPPORTED_DIETS,
  type AllergenType,
  type DietType,
} from "../types/api";

interface FieldErrors {
  name?: string;
  email?: string;
  password?: string;
  city?: string;
  defaultBudget?: string;
}

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = getSafeRedirectPath(location.state);

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [city, setCity] = useState("Bengaluru");
  const [address, setAddress] = useState("");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<AllergenType[]>([]);
  const [defaultBudget, setDefaultBudget] = useState("");
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const toggleAllergen = (item: AllergenType) => {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  };

  const validate = () => {
    const next: FieldErrors = {};
    if (!name.trim()) next.name = "Enter your full name.";
    if (!email.trim()) {
      next.email = "Enter your email address.";
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      next.email = "Enter a valid email address.";
    }
    if (password.length < 8) {
      next.password = "Password must be at least 8 characters.";
    }
    if (!city.trim()) next.city = "Select your delivery city.";
    if (defaultBudget.trim()) {
      const parsed = parseBudgetInput(defaultBudget);
      if (parsed.error) {
        next.defaultBudget = parsed.error;
      }
    }
    setFieldErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (!validate()) return;

    const parsedBudget = parseBudgetInput(defaultBudget);
    if (parsedBudget.error) {
      setFieldErrors((prev) => ({ ...prev, defaultBudget: parsedBudget.error }));
      return;
    }

    setIsSubmitting(true);
    try {
      await register({
        name: name.trim(),
        email: email.trim(),
        password,
        city: city.trim(),
        address: address.trim() ? address.trim() : undefined,
        diet,
        allergens,
        default_budget: parsedBudget.value,
      });
      navigate(redirectTo, { replace: true });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Could not create account. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AuthLayout
      title="Create account"
      subtitle="Set your delivery city and dietary preferences so every search stays relevant."
      footer={
        <span>
          Already have an account?{" "}
          <Link
            to="/login"
            state={location.state}
            className="text-forest font-medium hover:underline underline-offset-4"
          >
            Sign in
          </Link>
        </span>
      }
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {error && <Alert variant="error">{error}</Alert>}

        <Input
          label="Full name"
          name="name"
          autoComplete="name"
          placeholder="Aarav Sharma"
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            if (fieldErrors.name) setFieldErrors((prev) => ({ ...prev, name: undefined }));
          }}
          error={fieldErrors.name}
          required
        />

        <Input
          label="Email address"
          type="email"
          name="email"
          autoComplete="email"
          placeholder="you@example.com"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            if (fieldErrors.email) setFieldErrors((prev) => ({ ...prev, email: undefined }));
          }}
          error={fieldErrors.email}
          required
        />

        <Input
          label="Password"
          type={showPassword ? "text" : "password"}
          name="password"
          autoComplete="new-password"
          placeholder="At least 8 characters"
          hint="Minimum 8 characters."
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            if (fieldErrors.password) {
              setFieldErrors((prev) => ({ ...prev, password: undefined }));
            }
          }}
          endAdornment={
            <button
              type="button"
              onClick={() => setShowPassword((prev) => !prev)}
              aria-label={showPassword ? "Hide password" : "Show password"}
              aria-pressed={showPassword}
              className="p-1.5 rounded text-ink-tertiary hover:text-ink hover:bg-ivory cursor-pointer"
            >
              {showPassword ? (
                <EyeOff className="h-4 w-4" strokeWidth={1.6} aria-hidden="true" />
              ) : (
                <Eye className="h-4 w-4" strokeWidth={1.6} aria-hidden="true" />
              )}
            </button>
          }
          error={fieldErrors.password}
          required
        />

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Select
            label="Delivery city"
            name="city"
            value={city}
            onChange={(e) => setCity(e.target.value)}
            options={SUPPORTED_CITIES.map((c) => ({ value: c, label: c }))}
            error={fieldErrors.city}
            required
          />

          <Select
            label="Dietary preference"
            name="diet"
            value={diet}
            onChange={(e) => setDiet(e.target.value as DietType)}
            options={SUPPORTED_DIETS.map((d) => ({ value: d.value, label: d.label }))}
          />
        </div>

        <Input
          label="Delivery address"
          name="address"
          autoComplete="street-address"
          placeholder="Optional street, area, or landmark"
          value={address}
          onChange={(e) => setAddress(e.target.value)}
        />

        <Input
          label="Default order budget (INR)"
          type="text"
          inputMode="decimal"
          name="default_budget"
          autoComplete="off"
          placeholder="Optional, e.g. 500"
          hint="Orders above this amount require separate approval."
          value={defaultBudget}
          onChange={(e) => {
            setDefaultBudget(e.target.value);
            if (fieldErrors.defaultBudget) {
              setFieldErrors((prev) => ({ ...prev, defaultBudget: undefined }));
            }
          }}
          error={fieldErrors.defaultBudget}
        />

        <fieldset className="space-y-2">
          <legend className="text-[13px] font-medium text-ink leading-5">
            Allergens to exclude{" "}
            <span className="text-ink-tertiary font-normal">(optional)</span>
          </legend>
          <div className="grid grid-cols-1 min-[340px]:grid-cols-2 sm:grid-cols-3 gap-2">
            {SUPPORTED_ALLERGENS.map((item) => {
              const checked = allergens.includes(item.value);
              return (
                <label
                  key={item.value}
                  className={`flex items-center gap-2 px-2.5 py-2 border rounded-md text-[13px] cursor-pointer select-none min-w-0 ${
                    checked
                      ? "bg-forest-soft border-forest/40 text-forest font-medium"
                      : "bg-surface border-border text-ink-secondary hover:border-border-strong"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleAllergen(item.value)}
                    className="h-3.5 w-3.5 accent-forest rounded shrink-0"
                  />
                  <span className="truncate">{item.label}</span>
                </label>
              );
            })}
          </div>
        </fieldset>

        <div className="pt-2">
          <Button type="submit" fullWidth size="lg" isLoading={isSubmitting}>
            {isSubmitting ? "Creating account…" : "Create account"}
          </Button>
        </div>
      </form>
    </AuthLayout>
  );
}
