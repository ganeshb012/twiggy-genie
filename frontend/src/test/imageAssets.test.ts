import { describe, expect, it } from "vitest";
import {
  getDishImage,
  getRestaurantImage,
  normalizeDishBaseName,
} from "../lib/imageAssets";

describe("imageAssets", () => {
  describe("normalizeDishBaseName", () => {
    it("strips common trailing variant suffixes", () => {
      expect(normalizeDishBaseName("Masala Dosa (Regular)")).toBe("masala dosa");
      expect(normalizeDishBaseName("Paneer Butter Masala (Special)")).toBe(
        "paneer butter masala"
      );
      expect(normalizeDishBaseName("Jeera Rice (Large)")).toBe("jeera rice");
      expect(normalizeDishBaseName("Idli Sambar (Combo)")).toBe("idli sambar");
      expect(normalizeDishBaseName("Dal Makhani (Jain)")).toBe("dal makhani");
    });

    it("preserves meaningful qualifiers like (Coastal)", () => {
      expect(normalizeDishBaseName("Veg Thali (Coastal)")).toBe(
        "veg thali (coastal)"
      );
      expect(normalizeDishBaseName("Veg Thali (Coastal) (Regular)")).toBe(
        "veg thali (coastal)"
      );
    });
  });

  describe("getRestaurantImage", () => {
    const cuisines = [
      "South Indian",
      "North Indian",
      "Biryani",
      "Chinese",
      "Desserts",
      "Street Food",
      "Healthy",
      "Seafood",
    ];

    it("maps all 8 dataset cuisines to local WebP covers", () => {
      for (const cuisine of cuisines) {
        const resolved = getRestaurantImage(cuisine, `${cuisine} House`);
        expect(resolved).not.toBeNull();
        expect(resolved?.src).toMatch(/^\/images\/restaurants\/[a-z-]+\.webp$/);
        expect(resolved?.alt).toContain(`${cuisine} House`);
        expect(resolved?.isRepresentativeSpread).toBe(true);
      }
    });

    it("returns null for unknown cuisines", () => {
      expect(getRestaurantImage("Martian Cuisine")).toBeNull();
      expect(getRestaurantImage(undefined)).toBeNull();
    });
  });

  describe("getDishImage", () => {
    it("resolves dedicated close-up photos for exact dishes and their variants", () => {
      const dosa = getDishImage("Masala Dosa (Combo)", "veg", "South Indian");
      expect(dosa?.src).toBe("/images/dishes/masala-dosa.webp");
      expect(dosa?.isRepresentativeSpread).toBe(false);

      const paneer = getDishImage("Paneer Butter Masala (Large)", "veg", "North Indian");
      expect(paneer?.src).toBe("/images/dishes/paneer-butter-masala.webp");

      const dal = getDishImage("Dal Makhani (Special)", "veg", "North Indian");
      expect(dal?.src).toBe("/images/dishes/dal-makhani.webp");

      const idli = getDishImage("Idli Sambar (Regular)", "veg", "South Indian");
      expect(idli?.src).toBe("/images/dishes/idli-sambar.webp");

      const jeera = getDishImage("Jeera Rice (Regular)", "veg", "North Indian");
      expect(jeera?.src).toBe("/images/dishes/jeera-rice.webp");
    });

    it("never returns seafood or non-veg imagery for vegetarian or Jain dishes", () => {
      const coastalVeg = getDishImage("Veg Thali (Coastal)", "veg", "Seafood");
      expect(coastalVeg).toBeNull();

      const spoofedFish = getDishImage("Fish Fry", "veg", "Seafood");
      expect(spoofedFish).toBeNull();

      const spoofedPrawn = getDishImage("Prawn Curry (Large)", "jain", "Seafood");
      expect(spoofedPrawn).toBeNull();

      const spoofedCrab = getDishImage("Crab Masala", "veg", "Seafood");
      expect(spoofedCrab).toBeNull();
    });

    it("returns seafood spread for genuine non-veg seafood dishes", () => {
      const fish = getDishImage("Fish Fry (Regular)", "nonveg", "Seafood");
      expect(fish?.src).toBe("/images/restaurants/seafood.webp");
      expect(fish?.dietClass).toBe("nonveg");
    });

    it("never returns external URLs or invented paths", () => {
      const samples: Array<[string, string, string]> = [
        ["Pav Bhaji (Regular)", "veg", "Street Food"],
        ["Veg Dum Biryani (Large)", "veg", "Biryani"],
        ["Gulab Jamun (Combo)", "veg", "Desserts"],
        ["Quinoa Salad (Special)", "veg", "Healthy"],
        ["Veg Hakka Noodles (Regular)", "veg", "Chinese"],
        ["Butter Chicken (Large)", "nonveg", "North Indian"],
        ["Unknown Dish XYZ", "veg", "North Indian"],
      ];
      for (const [name, diet, cuisine] of samples) {
        const res = getDishImage(name, diet, cuisine);
        if (res) {
          expect(res.src).toMatch(/^\/images\/(dishes|restaurants)\/[a-z-]+\.webp$/);
        }
      }
    });
  });
});
