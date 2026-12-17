import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { BuyerPhotoGallery, ListingPhotoEditor, PhotoPicker } from "./availability-photos";

vi.mock("@/lib/api", () => ({ api: vi.fn(), ApiError: class extends Error {} }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
const photo = { id: "photo-one", uploaded_at: "2026-12-17T10:00:00Z" };
const mockApi = vi.mocked(api);

describe("explicit crop photo sharing", () => {
  beforeEach(() => { mockApi.mockReset(); });
  afterEach(() => { cleanup(); });

  it("does not display a late photo response from a previously selected crop", async () => {
    let resolveOld!: (value: typeof photo[]) => void;
    mockApi.mockImplementation((path) => path.includes("old")
      ? new Promise((resolve) => { resolveOld = resolve; }) : Promise.resolve([]));
    const { rerender } = render(<PhotoPicker cycleId="old" selected={[]} onChange={vi.fn()} />);
    rerender(<PhotoPicker cycleId="new" selected={[]} onChange={vi.fn()} />);
    await screen.findByText(/Add a photo to this crop/);
    await act(async () => resolveOld([photo]));
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("stops sharing and clears the saved photo selection", async () => {
    mockApi.mockResolvedValue([photo]);
    const saved = vi.fn().mockResolvedValue(undefined);
    render(<ListingPhotoEditor listing={{ id: "listing", crop_cycle_id: "crop", show_photos: true, shared_photo_ids: [photo.id] }} onSaved={saved} />);
    fireEvent.click(screen.getByText(/Manage buyer photos/));
    await screen.findByRole("checkbox");
    fireEvent.click(screen.getByRole("button", { name: "Stop sharing photos" }));
    await waitFor(() => expect(mockApi).toHaveBeenCalledWith("/availability/listing", {
      method: "PATCH", json: { show_photos: false, shared_photo_ids: [] },
    }));
    await waitFor(() => expect(saved).toHaveBeenCalledOnce());
  });

  it("renders server-selected photos with upload dates and authenticated content URLs", async () => {
    mockApi.mockResolvedValue([photo]);
    render(<BuyerPhotoGallery availabilityId="listing" />);
    const image = await screen.findByRole("img");
    expect(image).toHaveAttribute("src", `/api/v1/media/${photo.id}/content`);
    expect(screen.getByText(/^Uploaded /)).toBeInTheDocument();
    expect(screen.getByText(/do not certify crop quality/)).toBeInTheDocument();
  });
});
