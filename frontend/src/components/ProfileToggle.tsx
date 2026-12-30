import type { Profile } from "../api/types";

const OPTIONS: { value: Profile; label: string }[] = [
  { value: "standard", label: "Walking" },
  { value: "wheelchair", label: "Wheelchair" },
];

interface ProfileToggleProps {
  profile: Profile;
  onChange: (profile: Profile) => void;
}

/** Choose how the user travels. Native radio buttons give arrow-key support for free. */
export default function ProfileToggle({ profile, onChange }: ProfileToggleProps) {
  return (
    <fieldset className="profile-toggle">
      <legend>Travel profile</legend>
      <div className="profile-options">
        {OPTIONS.map(({ value, label }) => (
          <label key={value}>
            <input
              type="radio"
              name="profile"
              value={value}
              checked={profile === value}
              onChange={() => onChange(value)}
            />
            <span>{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
