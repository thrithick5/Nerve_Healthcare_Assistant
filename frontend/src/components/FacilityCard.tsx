import type { Facility } from '../types'

interface FacilityCardProps {
  facility: Facility
  index: number
}

function getCategoryMeta(facility: Facility): { label: string; className: string } | null {
  const raw = (facility.category || facility.facility_type || '').toLowerCase()
  if (!raw) return null
  if (raw.includes('pharmacy') || raw.includes('chemist') || raw.includes('medical store')) {
    return {
      label: 'Pharmacy',
      className: 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-900/25 dark:text-emerald-300 dark:border-emerald-800/40',
    }
  }
  if (raw.includes('clinic')) {
    return {
      label: 'Clinic',
      className: 'bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-900/25 dark:text-indigo-300 dark:border-indigo-800/40',
    }
  }
  if (raw.includes('hospital')) {
    return {
      label: 'Hospital',
      className: 'bg-blue-50 text-blue-700 border-blue-200 dark:bg-blue-900/25 dark:text-blue-300 dark:border-blue-800/40',
    }
  }
  return {
    label: (facility.category || facility.facility_type || '').replace(/^\w/, (c) => c.toUpperCase()),
    className: 'bg-surface-secondary text-text-secondary border-border',
  }
}

function isChiefOrHodRole(role?: string): boolean {
  return Boolean(role && /\b(chief|hod|head)\b/i.test(role))
}

export function FacilityCard({ facility, index }: FacilityCardProps) {
  const {
    name,
    rating,
    review_count,
    address,
    maps_url,
    facility_type,
    category,
    distance_km,
    phone,
    opening_hours,
    emergency,
    doctors,
    recommended_specialist,
  } = facility

  const categoryMeta = getCategoryMeta(facility)
  const isPharmacy =
    category?.toLowerCase() === 'pharmacy' ||
    (!category && facility_type?.toLowerCase().includes('pharmacy'))
  const is247 = Boolean(opening_hours && /24\s*\/\s*7/i.test(opening_hours))
  const hasDoctors = Boolean(doctors && doctors.length > 0)
  const showDoctorBox = !isPharmacy && (hasDoctors || Boolean(recommended_specialist))

  const renderStars = (value: number) => {
    const full = Math.floor(value)
    const hasHalf = value - full >= 0.5
    const empty = 5 - full - (hasHalf ? 1 : 0)
    return (
      <span className="inline-flex items-center gap-0.5">
        {Array.from({ length: full }).map((_, i) => (
          <span key={`f-${i}`} className="text-amber-400 text-sm">★</span>
        ))}
        {hasHalf && <span className="text-amber-400 text-sm">★</span>}
        {Array.from({ length: empty }).map((_, i) => (
          <span key={`e-${i}`} className="text-gray-300 dark:text-gray-600 text-sm">☆</span>
        ))}
      </span>
    )
  }

  return (
    <div className="border border-border rounded-xl p-4 hover:border-primary-300 dark:hover:border-primary-700 transition-colors bg-surface">
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1.5">
            <span className="text-xs font-bold text-primary-600 dark:text-primary-400 bg-primary-50 dark:bg-primary-900/20 rounded-full w-6 h-6 flex items-center justify-center shrink-0">
              {index}
            </span>
            <h4 className="font-semibold text-sm text-text-primary truncate">
              {name}
            </h4>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 ml-8 mb-1.5">
            {categoryMeta && (
              <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border ${categoryMeta.className}`}>
                {categoryMeta.label}
              </span>
            )}
            {emergency && (
              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-red-50 text-red-700 border border-red-200 dark:bg-red-900/25 dark:text-red-300 dark:border-red-800/40">
                Emergency
              </span>
            )}
            {is247 && (
              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-900/25 dark:text-emerald-300 dark:border-emerald-800/40">
                24/7
              </span>
            )}
            {distance_km !== undefined && distance_km !== null && (
              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-surface-secondary text-text-secondary border border-border-subtle">
                {distance_km.toFixed(1)} km
              </span>
            )}
            {facility_type && (!categoryMeta || facility_type.toLowerCase() !== categoryMeta.label.toLowerCase()) && (
              <span className="text-xs text-text-tertiary">
                {facility_type}
              </span>
            )}
          </div>

          {rating !== undefined && rating !== null && (
            <div className="flex items-center gap-2 ml-8 mb-1">
              {renderStars(rating)}
              <span className="text-sm font-medium text-text-primary">{rating}</span>
              {review_count !== undefined && review_count !== null && (
                <span className="text-xs text-text-tertiary">({review_count.toLocaleString()} reviews)</span>
              )}
            </div>
          )}

          {address && (
            <p className="text-xs text-text-secondary ml-8 mt-1 flex items-start gap-1.5">
              <svg className="w-3.5 h-3.5 shrink-0 mt-0.5 text-text-tertiary" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z" />
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 11a3 3 0 11-6 0 3 3 0 016 0z" />
              </svg>
              <span>{address}</span>
            </p>
          )}

          {(phone || opening_hours) && (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 ml-8 mt-1.5 text-xs text-text-secondary">
              {phone && (
                <a
                  href={`tel:${phone.replace(/[^\d+]/g, '') || phone}`}
                  className="inline-flex items-center gap-1 text-primary-600 dark:text-primary-400 hover:underline font-medium"
                >
                  <svg className="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 5a2 2 0 012-2h3.28a1 1 0 01.948.684l1.498 4.493a1 1 0 01-.502 1.21l-2.257 1.13a11.042 11.042 0 005.516 5.516l1.13-2.257a1 1 0 011.21-.502l4.493 1.498a1 1 0 01.684.949V19a2 2 0 01-2 2h-1C9.716 21 3 14.284 3 6V5z" />
                  </svg>
                  {phone}
                </a>
              )}
              {opening_hours && (
                <span className="inline-flex items-center gap-1 text-text-tertiary">
                  <svg className="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  {opening_hours}
                </span>
              )}
            </div>
          )}

          {showDoctorBox && (
            <div className="ml-8 mt-2.5 p-2.5 rounded-lg bg-surface-secondary/70 border border-border-subtle">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-text-secondary mb-1">
                <svg className="w-3.5 h-3.5 text-primary-600 dark:text-primary-400 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5.121 17.804A13.937 13.937 0 0112 16c2.5 0 4.847.655 6.879 1.804M15 10a3 3 0 11-6 0 3 3 0 016 0zm6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                Ask for Doctor / Specialist
              </div>
              {hasDoctors && doctors ? (
                <ul className="space-y-1.5">
                  {doctors.map((doc, i) => {
                    const isChiefOrHod = isChiefOrHodRole(doc.role)
                    const metaLine = [doc.role, doc.specialty].filter(Boolean).join(' · ')
                    return (
                      <li key={`${doc.name}-${i}`} className="flex items-start justify-between gap-2 text-xs">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
                            <span className="font-medium text-text-primary">{doc.name}</span>
                            {isChiefOrHod && (
                              <span className="inline-flex items-center px-1.5 py-0.5 rounded-full text-[10px] font-semibold bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-900/25 dark:text-amber-300 dark:border-amber-800/40">
                                Chief / HOD
                              </span>
                            )}
                            {doc.qualifications && (
                              <span className="text-[11px] text-text-tertiary">
                                {doc.qualifications}
                              </span>
                            )}
                          </div>
                          {metaLine && (
                            <p className="text-[11px] text-text-secondary">
                              {metaLine}
                            </p>
                          )}
                        </div>
                        {doc.source_url && (
                          <a
                            href={doc.source_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            title={`Verify ${doc.name}`}
                            aria-label={`View source for ${doc.name}`}
                            className="shrink-0 p-1 rounded text-text-tertiary hover:text-primary-600 dark:hover:text-primary-400 transition-colors"
                          >
                            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
                            </svg>
                          </a>
                        )}
                      </li>
                    )
                  })}
                </ul>
              ) : (
                <p className="text-xs text-text-secondary">
                  Ask reception for: <span className="font-medium text-text-primary">{recommended_specialist}</span>
                </p>
              )}
            </div>
          )}
        </div>

        <a
          href={maps_url}
          target="_blank"
          rel="noopener noreferrer"
          className="shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-white bg-primary-600 hover:bg-primary-700 rounded-lg transition-colors"
        >
          <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 20l-5.447-2.724A1 1 0 013 16.382V5.618a1 1 0 011.447-.894L9 7m0 13l6-3m-6 3V7m6 10l4.553 2.276A1 1 0 0021 18.382V7.618a1 1 0 00-.553-.894L15 4m0 13V4m0 0L9 7" />
          </svg>
          Maps
        </a>
      </div>
    </div>
  )
}
