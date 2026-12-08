# KrishiTech — screen designs

Phase 1, revision 2 (8 Dec 2026). Sample data only, for design review.

| Folder | What it is | How to view |
|---|---|---|
| `png/` | Every artboard as a PNG at 2× resolution | Any image viewer |
| `standalone/` | Every artboard as a plain HTML page (no design tool needed; Inter font bundled locally) | Open the `.html` file in a browser |
| `screens/` | Design-canvas sources (`*.dc.html` + `canvas.json`) | The KrishiTech design canvas artifact |

| Page | Artboards |
|---|---|
| Design system | Main |
| Sign-in & onboarding | AuthLogin, BuyerRegistration, FarmerOnboardingMobile |
| Farmer | FarmerHomeMobile, FarmerCropCycle, FarmerPrices, FarmerDashboardDesktop, FarmerRecordHarvestMobile |
| Buyer | BuyerMatches, BuyerOffer, BuyerDashboard, BuyerCreateRequirement |
| WhatsApp | WhatsAppLinking, WhatsAppConversation (design mock, not a real chat) |
| Admin | AdminDashboard, AdminImport |

The standalone pages and PNGs are generated from `screens/`; if they ever differ, `screens/` is the source. Inter is licensed under the SIL Open Font License (`standalone/fonts/OFL-LICENSE.txt`).
