import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Check, ChevronDown, ChevronRight } from "lucide-react";
import { AppShell } from "../layouts/AppShell";
import { Alert } from "../components/ui/Alert";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { Select } from "../components/ui/Select";
import { useAuth } from "../context/AuthContext";
import { api, ApiError, formatDecimalInput } from "../lib/apiClient";
import { parseBudgetInput } from "../lib/formInputs";
import {
  SUPPORTED_ALLERGENS,
  SUPPORTED_CITIES,
  SUPPORTED_DIETS,
  type AllergenType,
  type ConversationSummary,
  type DietType,
  type ProfileUpdateRequest,
} from "../types/api";

export function ProfilePage() {
  const { profile, updateProfile, refreshProfile } = useAuth();
  const navigate = useNavigate();

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);

  const [name, setName] = useState(profile?.name ?? "");
  const [city, setCity] = useState(profile?.city ?? "Bengaluru");
  const [address, setAddress] = useState(profile?.address ?? "");
  const [diet, setDiet] = useState<DietType>(profile?.diet ?? "veg");
  const [allergens, setAllergens] = useState<AllergenType[]>(profile?.allergens ?? []);
  const [defaultBudget, setDefaultBudget] = useState(
    formatDecimalInput(profile?.default_budget)
  );
  const [latitude, setLatitude] = useState(formatDecimalInput(profile?.latitude));
  const [longitude, setLongitude] = useState(formatDecimalInput(profile?.longitude));
  const [showAdvancedLocation, setShowAdvancedLocation] = useState(false);

  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);

  const loadConversations = useCallback(async () => {
    setIsLoadingList(true);
    setListError(null);
    try {
      const response = await api.conversations.list(1, 40);
      setConversations(response.items);
    } catch (err: unknown) {
      setListError(
        err instanceof ApiError ? err.message : "Could not load conversations."
      );
    } finally {
      setIsLoadingList(false);
    }
  }, []);

  useEffect(() => {
    void loadConversations();
    void refreshProfile().catch(() => {
      // Keep current profile state if refresh fails transiently
    });
  }, [loadConversations, refreshProfile]);

  useEffect(() => {
    if (!profile) return;
    setName(profile.name);
    setCity(profile.city);
    setAddress(profile.address ?? "");
    setDiet(profile.diet);
    setAllergens(profile.allergens);
    setDefaultBudget(formatDecimalInput(profile.default_budget));
    setLatitude(formatDecimalInput(profile.latitude));
    setLongitude(formatDecimalInput(profile.longitude));
  }, [profile]);

  const handleCreateConversation = async () => {
    setIsCreating(true);
    try {
      const created = await api.conversations.create({});
      navigate(`/conversations/${created.id}`);
    } finally {
      setIsCreating(false);
    }
  };

  const toggleAllergen = (item: AllergenType) => {
    setSavedMessage(null);
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSavedMessage(null);

    if (!name.trim()) {
      setError("Name cannot be empty.");
      return;
    }

    const payload: ProfileUpdateRequest = {
      name: name.trim(),
      city: city.trim(),
      address: address.trim() ? address.trim() : null,
      diet,
      allergens,
    };

    if (defaultBudget.trim()) {
      const parsedBudget = parseBudgetInput(defaultBudget);
      if (parsedBudget.error) {
        setError(parsedBudget.error);
        return;
      }
      payload.default_budget = parsedBudget.value;
    } else {
      payload.default_budget = null;
    }

    if (latitude.trim()) {
      const parsedLat = Number(latitude);
      if (!Number.isFinite(parsedLat) || parsedLat < -90 || parsedLat > 90) {
        setShowAdvancedLocation(true);
        setError("Latitude must be between -90 and 90.");
        return;
      }
      payload.latitude = parsedLat;
    }

    if (longitude.trim()) {
      const parsedLng = Number(longitude);
      if (!Number.isFinite(parsedLng) || parsedLng < -180 || parsedLng > 180) {
        setShowAdvancedLocation(true);
        setError("Longitude must be between -180 and 180.");
        return;
      }
      payload.longitude = parsedLng;
    }

    setIsSaving(true);
    try {
      await updateProfile(payload);
      setSavedMessage("Your profile and ordering preferences have been saved.");
    } catch (err: unknown) {
      setError(
        err instanceof ApiError ? err.message : "Could not update profile preferences."
      );
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <AppShell
      conversations={conversations}
      isLoadingConversations={isLoadingList}
      conversationsError={listError}
      onRetryConversations={() => void loadConversations()}
      onCreateConversation={() => void handleCreateConversation()}
      isCreatingConversation={isCreating}
      pageTitle="Profile & preferences"
    >
      <div className="w-full max-w-[680px] mx-auto px-3.5 sm:px-8 py-6 sm:py-10 space-y-6 sm:space-y-7 min-w-0">
        <div className="space-y-1.5">
          <h2 className="font-serif text-[26px] sm:text-[28px] leading-[1.2] tracking-[-0.015em] text-ink font-normal">
            Profile &amp; preferences
          </h2>
          <p className="text-[14px] text-ink-secondary leading-5">
            Changes apply immediately to future searches, cart validation, and budget
            checks.
          </p>
        </div>

        <form onSubmit={handleSubmit} noValidate className="space-y-5 sm:space-y-6 min-w-0">
          {error && <Alert variant="error">{error}</Alert>}
          {savedMessage && <Alert variant="success">{savedMessage}</Alert>}

          {/* Personal details */}
          <section className="rounded-lg bg-surface border border-border p-4 sm:p-6 space-y-4 min-w-0">
            <h3 className="text-[14px] font-medium text-ink">Personal details</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input
                label="Full name"
                name="name"
                autoComplete="name"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setSavedMessage(null);
                }}
                required
              />
              <Input
                label="Email address"
                type="email"
                name="email"
                autoComplete="email"
                value={profile?.email ?? ""}
                disabled
                hint="Email cannot be changed."
              />
            </div>
          </section>

          {/* Delivery location */}
          <section className="rounded-lg bg-surface border border-border p-4 sm:p-6 space-y-4 min-w-0">
            <h3 className="text-[14px] font-medium text-ink">Delivery location</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Select
                label="City"
                name="city"
                value={city}
                onChange={(e) => {
                  setCity(e.target.value);
                  setSavedMessage(null);
                }}
                options={SUPPORTED_CITIES.map((c) => ({ value: c, label: c }))}
                required
              />
              <Input
                label="Default budget (INR)"
                type="text"
                inputMode="decimal"
                name="default_budget"
                autoComplete="off"
                placeholder="No default limit"
                hint="Leave blank for no default budget limit."
                value={defaultBudget}
                onChange={(e) => {
                  setDefaultBudget(e.target.value);
                  setSavedMessage(null);
                }}
              />
            </div>

            <Input
              label="Street address"
              name="address"
              autoComplete="street-address"
              placeholder="House/flat number, street, area"
              value={address}
              onChange={(e) => {
                setAddress(e.target.value);
                setSavedMessage(null);
              }}
            />

            <div className="border-t border-border pt-3">
              <button
                type="button"
                onClick={() => setShowAdvancedLocation((prev) => !prev)}
                aria-expanded={showAdvancedLocation}
                aria-controls="advanced-location-settings"
                className="inline-flex items-center gap-1.5 text-[13px] font-medium text-ink-secondary hover:text-ink cursor-pointer"
              >
                {showAdvancedLocation ? (
                  <ChevronDown className="h-4 w-4 text-ink-tertiary shrink-0" aria-hidden="true" />
                ) : (
                  <ChevronRight className="h-4 w-4 text-ink-tertiary shrink-0" aria-hidden="true" />
                )}
                Advanced location settings
                <span className="text-[12px] font-normal text-ink-tertiary">
                  (optional)
                </span>
              </button>

              {showAdvancedLocation && (
                <div
                  id="advanced-location-settings"
                  className="mt-3.5 space-y-3"
                >
                  <p className="text-[12.5px] text-ink-tertiary leading-5">
                    Optionally specify exact delivery coordinates. When omitted, ETA
                    uses your selected city center.
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <Input
                      label="Latitude"
                      type="number"
                      name="latitude"
                      step="0.000001"
                      placeholder="e.g. 12.9716"
                      value={latitude}
                      onChange={(e) => {
                        setLatitude(e.target.value);
                        setSavedMessage(null);
                      }}
                    />
                    <Input
                      label="Longitude"
                      type="number"
                      name="longitude"
                      step="0.000001"
                      placeholder="e.g. 77.5946"
                      value={longitude}
                      onChange={(e) => {
                        setLongitude(e.target.value);
                        setSavedMessage(null);
                      }}
                    />
                  </div>
                </div>
              )}
            </div>
          </section>

          {/* Dietary preferences & allergens */}
          <section className="rounded-lg bg-surface border border-border p-4 sm:p-6 space-y-5 min-w-0">
            <h3 className="text-[14px] font-medium text-ink">
              Dietary preferences &amp; allergen exclusions
            </h3>

            <fieldset className="space-y-2 min-w-0">
              <legend className="text-[13px] font-medium text-ink">
                Dietary preference
              </legend>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {SUPPORTED_DIETS.map((option) => {
                  const selected = diet === option.value;
                  return (
                    <label
                      key={option.value}
                      className={`flex items-start gap-2.5 p-3 border rounded-md cursor-pointer min-w-0 ${
                        selected
                          ? "bg-forest-soft border-forest/40"
                          : "bg-canvas border-border hover:border-border-strong"
                      }`}
                    >
                      <input
                        type="radio"
                        name="diet"
                        value={option.value}
                        checked={selected}
                        onChange={() => {
                          setDiet(option.value);
                          setSavedMessage(null);
                        }}
                        className="mt-0.5 accent-forest shrink-0"
                      />
                      <div className="min-w-0">
                        <p className="text-[13.5px] font-medium text-ink leading-5">
                          {option.label}
                        </p>
                        <p className="text-[12px] text-ink-tertiary leading-4">
                          {option.description}
                        </p>
                      </div>
                    </label>
                  );
                })}
              </div>
            </fieldset>

            <fieldset className="space-y-2 min-w-0">
              <legend className="text-[13px] font-medium text-ink">
                Excluded allergens
              </legend>
              <div className="grid grid-cols-1 min-[340px]:grid-cols-2 sm:grid-cols-3 gap-2">
                {SUPPORTED_ALLERGENS.map((item) => {
                  const checked = allergens.includes(item.value);
                  return (
                    <label
                      key={item.value}
                      className={`flex items-center gap-2 px-3 py-2 border rounded-md text-[13px] cursor-pointer select-none min-w-0 ${
                        checked
                          ? "bg-forest-soft border-forest/40 text-forest font-medium"
                          : "bg-canvas border-border text-ink-secondary hover:border-border-strong"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleAllergen(item.value)}
                        className="h-3.5 w-3.5 accent-forest shrink-0"
                      />
                      <span className="truncate">{item.label}</span>
                    </label>
                  );
                })}
              </div>
            </fieldset>
          </section>

          <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-3 pt-1">
            <Button
              type="button"
              variant="secondary"
              className="w-full sm:w-auto"
              onClick={() => navigate("/")}
            >
              Back to workspace
            </Button>
            <Button
              type="submit"
              className="w-full sm:w-auto"
              isLoading={isSaving}
            >
              {!isSaving && <Check className="h-4 w-4" aria-hidden="true" />}
              {isSaving ? "Saving…" : "Save preferences"}
            </Button>
          </div>
        </form>
      </div>
    </AppShell>
  );
}
