import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

let sequence = 0

function testPassword() {
  const password = process.env.WARBRIDGE_E2E_USER_PASSWORD
  if (!password) throw new Error('Playwright did not configure the ephemeral E2E user password.')
  return password
}

function uniqueName(prefix: string) {
  sequence += 1
  return `${prefix} E2E ${Date.now()} ${sequence}`
}

function uniqueEmail(name: string) {
  return `${name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}@example.test`
}

async function register(page: Page, _hub: string, roleName: string) {
  const name = uniqueName(roleName)
  const email = uniqueEmail(name)
  const audience = roleName === 'NGO' ? 'Resource Providers' : roleName === 'Host' ? 'Service Providers' : 'Civilians'
  const registrationAction = roleName === 'NGO'
    ? 'Register as a resource provider'
    : roleName === 'Host'
      ? 'Register as a Service Provider'
      : 'Register for support'
  await page.locator('.audience-card').filter({ hasText: audience }).getByRole('button', { name: registrationAction, exact: true }).click()
  if (roleName === 'Host') {
    const typePicker = page.getByRole('combobox', { name: 'Service Provider type' })
    await expect(typePicker.locator('option')).toHaveText([
      'Hospital / Medical Organisation',
      'Shelter Operator',
      'Accommodation Provider',
      'Transport Provider',
      'Relief Volunteer',
      'Local Supplier',
    ])
  }
  await page.getByLabel(roleName === 'NGO' ? 'Resource Provider name or email' : roleName === 'Host' ? 'Service Provider name or email' : 'Name or email').fill(name)
  await page.getByLabel('Contact email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(testPassword())
  const registrationRequest = page.waitForRequest(request => request.url().includes('/api/auth/register') && request.method() === 'POST')
  await page.getByRole('button', { name: 'Create account' }).click()
  const payload = (await registrationRequest).postDataJSON() as Record<string, unknown>
  expect(payload.role).toBe(roleName === 'NGO' ? 'NGO' : roleName === 'Host' ? 'HOST' : 'DISPLACED')
  if (roleName === 'Host') {
    expect(payload.provider_type).toBe('Accommodation Provider')
  } else {
    expect(payload).not.toHaveProperty('provider_type')
  }
  await expect(page.getByRole('heading', { name: roleName === 'NGO' ? 'Resource Provider Dashboard' : roleName === 'Host' ? 'Service Provider Hub' : 'Welcome back!' })).toBeVisible()
  return { name, email }
}

async function signOut(page: Page, name: string) {
  await page.getByRole('button', { name: new RegExp(name) }).click()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('button', { name: 'Sign In', exact: true })).toBeVisible()
}

async function signIn(page: Page, _hub: string, roleName: string, email: string, expectedHeading: string) {
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  const accountType = roleName === 'Displaced' ? 'Civilian' : roleName === 'NGO' ? 'Resource Provider' : roleName === 'Host' ? 'Service Provider' : roleName
  await page.getByRole('tab', { name: accountType, exact: true }).click()
  await page.getByLabel(roleName === 'NGO' ? 'Resource Provider name or email' : roleName === 'Host' ? 'Service Provider name or email' : roleName === 'Administrator' ? 'Administrator username or email' : 'Name or email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(roleName === 'Administrator' ? process.env.WARBRIDGE_E2E_ADMIN_PASSWORD! : testPassword())
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: expectedHeading })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'WarBridge pages' })).toBeVisible()
}

async function approvePartner(page: Page, partnerName: string) {
  const email = process.env.WARBRIDGE_E2E_ADMIN_EMAIL
  const adminPassword = process.env.WARBRIDGE_E2E_ADMIN_PASSWORD
  if (!email || !adminPassword) throw new Error('Playwright did not configure the ephemeral E2E administrator.')
  await signIn(page, 'Trust & Safety', 'Administrator', email, 'Platform Analytics')

  const verificationRow = page.locator('.verification-row').filter({ hasText: partnerName })
  await expect(verificationRow).toBeVisible()
  await verificationRow.getByRole('button', { name: 'Approve', exact: true }).click()
  await expect(verificationRow).toHaveCount(0)
}

async function approveListing(page: Page, listingLabel: string) {
  await page.getByRole('tab', { name: /Pending Listings/ }).click()
  const listingRow = page.locator('.verification-row').filter({ hasText: listingLabel })
  await expect(listingRow).toBeVisible()
  await listingRow.getByRole('button', { name: 'Approve', exact: true }).click()
  await expect(listingRow).toHaveCount(0)
}

async function submitRequestAndComplete(
  page: Page,
  listingButton: 'Request help' | 'Request stay',
  publicListingName: string,
  hub: string,
  roleName: string,
  partnerName: string,
  partnerEmail: string,
  partnerHeading: string,
) {
  const displaced = await register(page, 'My Support', 'Displaced')
  await page.getByRole('button', { name: 'Find Help', exact: true }).click()
  await page.getByRole('button', { name: 'Find Shelters', exact: true }).click()
  const listing = page.locator('.listing').filter({ hasText: publicListingName })
  await expect(listing).toBeVisible()
  await listing.getByRole('button', { name: listingButton, exact: true }).click()
  await expect(page.locator('.toast[role="status"]')).toContainText('Help request submitted')
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await page.getByRole('button', { name: 'Open your portal', exact: true }).click()
  await signOut(page, displaced.name)
  await signIn(page, hub, roleName, partnerEmail, partnerHeading)
  const request = page.locator('.request-row:visible').first()
  await expect(request).toBeVisible()
  await expect(request.locator('.request-info small')).toHaveText(/.+·\s*Pending\s*·\s.+/)
  await request.getByRole('button', { name: 'Accept', exact: true }).click()
  await expect(page.locator('.toast[role="status"]')).toContainText('Request accepted')
  await expect(request.getByRole('button', { name: 'Complete', exact: true })).toBeVisible()
  await request.getByRole('button', { name: 'Complete', exact: true }).click()
  await expect(page.locator('.toast[role="status"]')).toContainText('Request completed')

  await signOut(page, partnerName)
  await signIn(page, 'My Support', 'Displaced', displaced.email, 'Welcome back!')
  await page.getByRole('button', { name: 'Ratings', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Share your experience.' })).toBeVisible()
  await page.getByLabel('Comment').fill('Helpful, respectful support.')
  await page.getByRole('button', { name: 'Submit rating', exact: true }).click()
  await expect(page.locator('.toast[role="status"]')).toContainText('Your rating was saved')
  await page.getByRole('button', { name: 'Close dialog' }).click()
}

test.beforeEach(async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('navigation', { name: 'WarBridge pages' })).toBeHidden()
  await expect(page.getByRole('navigation', { name: 'Public navigation' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Civilians', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Resource Providers', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Service Providers', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Administrators', exact: true })).toBeVisible()
})

test('registers and signs in a displaced user', async ({ page }) => {
  const account = await register(page, 'My Support', 'Displaced')
  await signOut(page, account.name)
  await signIn(page, 'My Support', 'Displaced', account.email, 'Welcome back!')
})

test('matches registration password rules and supports password visibility', async ({ page }) => {
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  await page.getByRole('button', { name: 'Create an account', exact: true }).click()
  const password = page.getByLabel('Password', { exact: true })
  await expect(password).toHaveAttribute('minlength', '12')
  await expect(password).toHaveAttribute('maxlength', '128')
  await password.fill('short-pass')
  await expect(password).toHaveJSProperty('validity.valid', false)
  await page.getByRole('button', { name: 'Show password' }).click()
  await expect(password).toHaveAttribute('type', 'text')
  await expect(page.getByRole('button', { name: 'Hide password' })).toHaveAttribute('aria-pressed', 'true')
})

test('distinguishes implemented AI capabilities from planned telecom integrations', async ({ page }) => {
  const capabilities = page.getByRole('region', { name: 'Current capabilities and planned integrations' })
  await expect(capabilities.getByRole('heading', { name: 'Available now' })).toBeVisible()
  await expect(capabilities).toContainText('SOS submission and privacy-controlled claim and escalation workflows')
  await expect(capabilities).toContainText('Physical inventory management, AI depletion risk analysis, and resource allocation')
  await expect(capabilities).toContainText('SMS command parser and missed-call information retrieval webhook & simulator')
  await expect(capabilities).toContainText('Service Provider role & type persistence')
  await expect(capabilities.getByRole('heading', { name: 'Planned / not yet connected' })).toBeVisible()
  await expect(capabilities).toContainText('Live TextBee Android telecom credentials')
})

test('supports civilian AI resource finder, first-aid guidance, and SMS command assistant', async ({ page }) => {
  await page.getByRole('button', { name: 'First-aid guidance', exact: true }).click()
  await page.getByLabel('Describe the situation').fill('boiling water burn on arm')
  await page.getByRole('button', { name: 'Get first-aid instructions', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText('Thermal Burns & Scalds')
  await page.getByRole('button', { name: 'Close dialog' }).click()

  await page.getByRole('button', { name: 'SMS assistant', exact: true }).click()
  await page.getByLabel('SMS message').fill('FOOD 04 Jaipur urgent')
  await page.getByRole('button', { name: 'Process SMS command', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText('SMS reply preview')
  await page.getByLabel('Caller phone number').fill('9988776655')
  await page.getByRole('button', { name: 'Simulate missed-call lookup', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText('Missed-call callback reply')
  await page.getByRole('button', { name: 'Close dialog' }).click()
})

test('provides live Resource Provider inventory AI, matching, and request workspaces', async ({ page }) => {
  await register(page, 'Resource Provider Hub', 'NGO')
  await page.getByRole('button', { name: 'Inventory', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Inventory', exact: true })).toBeVisible()
  await expect(page.getByText('AI Inventory Connected')).toBeVisible()
  await expect(page.getByRole('columnheader', { name: 'Available quantity' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Inventory AI assistance' })).toBeVisible()
  await page.getByRole('button', { name: 'Run analysis', exact: true }).click()
  await expect(page.getByText('No immediate stockout risks detected.')).toBeVisible()

  await page.getByRole('button', { name: 'Matching & Allocation', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Matching & Allocation', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Generate AI suggestions', exact: true })).toBeDisabled()

  await page.getByRole('button', { name: 'Incoming Requests', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Incoming Requests', exact: true })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Partner management workspace' })).toBeHidden()
})

test('navigates all Service Provider sidebar sections cleanly', async ({ page }) => {
  await register(page, 'Service Provider Hub', 'Host')
  await expect(page.getByText('Account awaiting administrator verification')).toBeVisible()
  const nav = page.getByRole('navigation', { name: 'Service Provider navigation' })
  await nav.getByRole('button', { name: 'My Services', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'My Services', exact: true })).toBeVisible()
  await nav.getByRole('button', { name: 'Accommodations', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Accommodations', exact: true })).toBeVisible()
  await nav.getByRole('button', { name: 'Alerts', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Alerts', exact: true })).toBeVisible()
  await nav.getByRole('button', { name: 'Dashboard', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Service Provider Hub', exact: true })).toBeVisible()
})

test('provides live administrator intelligence, anomaly, assistant, verification AI, and report tools', async ({ page }) => {
  await signIn(page, 'Trust & Safety', 'Administrator', process.env.WARBRIDGE_E2E_ADMIN_EMAIL!, 'Admin Panel')
  await page.getByRole('navigation', { name: 'Administrator navigation' }).getByRole('button', { name: 'Anomaly Detection', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Run scan', exact: true })).toBeVisible()
  await page.getByRole('navigation', { name: 'Administrator navigation' }).getByRole('button', { name: 'Admin Assistant', exact: true }).click()
  await expect(page.getByText('Read-only AI Assistant')).toBeVisible()
  await page.getByRole('button', { name: 'Which areas have the highest demand for food?', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Assistant answer', exact: true })).toBeVisible()
  await page.getByRole('navigation', { name: 'Administrator navigation' }).getByRole('button', { name: 'Reports', exact: true }).click()
  await page.getByRole('button', { name: 'Generate report', exact: true }).click()
  await expect(page.locator('.report-markdown-preview')).toContainText('# WarBridge Summary Report')
  await page.getByRole('navigation', { name: 'Administrator navigation' }).getByRole('button', { name: 'Organisation Verification', exact: true }).click()
  await expect(page.getByText('AI-assisted document verification ready.')).toBeVisible()
})

test('runs NGO shelter and service publishing, moderation, request, and rating workflows', async ({ page }) => {
  const ngo = await register(page, 'Partner Hub', 'NGO')
  await expect(page.getByRole('button', { name: 'Submit for review' })).toBeDisabled()
  await signOut(page, ngo.name)
  const adminEmail = process.env.WARBRIDGE_E2E_ADMIN_EMAIL
  if (!adminEmail) throw new Error('Playwright did not configure the ephemeral E2E administrator.')
  await approvePartner(page, ngo.name)
  await expect(page.getByText('Total users', { exact: true })).toBeVisible()
  await signOut(page, 'Administrator')

  await signIn(page, 'Partner Hub', 'NGO', ngo.email, 'Resource Provider Dashboard')
  await expect(page.getByRole('button', { name: 'Submit for review' })).toBeEnabled()
  const city = `Shelter City ${Date.now()}`
  await page.getByLabel('City', { exact: true }).first().fill(city)
  await page.getByLabel('Area', { exact: true }).fill('Central')
  await page.getByLabel('Phone', { exact: true }).fill('555-0100')
  await page.getByLabel('Address', { exact: true }).first().fill('Private address')
  await page.getByLabel('Beds available', { exact: true }).fill('3')
  await page.getByRole('button', { name: 'Submit for review', exact: true }).click()
  await expect(page.getByText('Pending admin review', { exact: true })).toBeVisible()
  const serviceCity = `Service City ${Date.now()}`
  const serviceForm = page.locator('.post-alert').filter({ hasText: 'List a food or healthcare service' })
  await serviceForm.getByLabel('Service name').fill('Community Kitchen')
  await serviceForm.getByLabel('Category').selectOption('Food')
  await serviceForm.getByLabel('City', { exact: true }).fill(serviceCity)
  await serviceForm.getByRole('button', { name: 'Submit service for review', exact: true }).click()
  await expect(page.locator('.toast[role="status"]')).toContainText('Service submitted for administrator review.')
  await signOut(page, ngo.name)

  await signIn(page, 'Trust & Safety', 'Administrator', adminEmail, 'Admin Panel')
  await approveListing(page, city)
  await approveListing(page, 'Community Kitchen')
  await signOut(page, 'Administrator')
  await page.reload()
  await submitRequestAndComplete(page, 'Request help', `${city} Community Shelter`, 'Partner Hub', 'NGO', ngo.name, ngo.email, 'Resource Provider Dashboard')
  await page.getByRole('button', { name: 'Find Help', exact: true }).click()
  await page.getByRole('navigation', { name: 'Public navigation' }).getByRole('button', { name: 'Services', exact: true }).click()
  await page.getByRole('combobox', { name: 'Filter services by category' }).selectOption('Food')
  await page.locator('.filters input').fill(serviceCity)
  await expect(page.locator('.service-listing').filter({ hasText: 'Community Kitchen' })).toBeVisible()
})

test('runs the host accommodation and request-handling journey', async ({ page }) => {
  const host = await register(page, 'Host Hub', 'Host')
  await signOut(page, host.name)
  await approvePartner(page, host.name)
  await signOut(page, 'Administrator')

  await signIn(page, 'Host Hub', 'Host', host.email, 'Service Provider Hub')
  const city = `Host City ${Date.now()}`
  await page.getByLabel('City', { exact: true }).first().fill(city)
  await page.getByLabel('Area', { exact: true }).fill('Riverside')
  await page.locator('label').filter({ hasText: /^Address/ }).locator('input').first().fill('Private host address')
  await page.getByLabel('Rooms available', { exact: true }).fill('2')
  await page.getByRole('button', { name: 'Submit for review', exact: true }).click()
  await expect(page.getByText('Pending admin review', { exact: true })).toBeVisible()
  await signOut(page, host.name)
  await signIn(page, 'Trust & Safety', 'Administrator', process.env.WARBRIDGE_E2E_ADMIN_EMAIL!, 'Admin Panel')
  await approveListing(page, city)
  await signOut(page, 'Administrator')
  await page.reload()

  const displaced = await register(page, 'My Support', 'Displaced')
  await page.getByRole('button', { name: 'Find Help', exact: true }).click()
  await page.getByRole('button', { name: 'Accommodations', exact: true }).click()
  const stay = page.locator('.listing').filter({ hasText: city })
  await expect(stay).toBeVisible()
  await stay.getByRole('button', { name: 'Request stay', exact: true }).click()
  await expect(page.locator('.toast[role="status"]')).toContainText('Help request submitted')
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await page.getByRole('button', { name: 'Open your portal', exact: true }).click()
  await signOut(page, displaced.name)
  await signIn(page, 'Host Hub', 'Host', host.email, 'Service Provider Hub')
  const request = page.locator('.request-row:visible').first()
  await expect(request).toBeVisible()
  await request.getByRole('button', { name: 'Accept', exact: true }).click()
  await expect(page.locator('.toast[role="status"]')).toContainText('Request accepted')
})

test('keeps public resources available when one resource endpoint fails', async ({ page }) => {
  await page.route('**/api/public/shelters', route => route.fulfill({ status: 503, json: { error: 'temporarily unavailable' } }))
  await page.route('**/api/public/alerts', route => route.fulfill({
    json: {
      alerts: [{
        id: 900003,
        title: 'Independent alert endpoint',
        message: 'This alert remains available.',
        type: 'Warning',
        partner_name: 'Community Partner',
        created_at: new Date().toISOString(),
        expires_at: null,
      }],
    },
  }))
  await page.reload()

  await page.getByRole('button', { name: 'Find Shelters', exact: true }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await page.getByRole('navigation', { name: 'Public navigation' }).getByRole('button', { name: 'Alerts', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Independent alert endpoint' })).toBeVisible()
})

test('searches shelters and accommodations by case-insensitive city and area', async ({ page }) => {
  const shelters = [{
    id: 900001,
    name: 'Search Test Shelter',
    city: 'Riverbend City',
    area: 'North Quarter',
    beds_available: 3,
    women_safe: 1,
    rating: 0,
    rating_count: 0,
    updated_at: new Date().toISOString(),
  }]
  let accommodations = [{
    id: 900002,
    city: 'Lakeview City',
    area: 'East Village',
    rooms_available: 2,
    women_only: 0,
    description: null,
    updated_at: new Date().toISOString(),
  }]
  await page.route('**/api/public/shelters', route => route.fulfill({ json: { shelters } }))
  await page.route('**/api/public/accommodations', route => route.fulfill({ json: { accommodations } }))
  await page.reload()

  await page.getByRole('button', { name: 'Find Shelters', exact: true }).click()
  const shelterSearch = page.getByRole('textbox', { name: 'Search by city...' })
  const shelter = page.locator('.listing').filter({ hasText: 'Search Test Shelter' })
  await shelterSearch.fill('  rIvErBeNd CiTy  ')
  await expect(shelter).toBeVisible()
  await shelterSearch.fill('  nOrTh QuArTeR  ')
  await expect(shelter).toBeVisible()
  await page.getByRole('button', { name: 'Close dialog' }).click()

  await page.getByRole('navigation', { name: 'Public navigation' }).getByRole('button', { name: 'Accommodations', exact: true }).click()
  const accommodationSearch = page.getByRole('textbox', { name: 'Search by city...' })
  const accommodation = page.locator('.listing').filter({ hasText: 'Lakeview City' })
  await accommodationSearch.fill('  lAkEvIeW CiTy  ')
  await expect(accommodation).toBeVisible()
  await accommodationSearch.fill('  eAsT vIlLaGe  ')
  await expect(accommodation).toBeVisible()

  accommodations = []
  await page.reload()
  await page.getByRole('navigation', { name: 'Public navigation' }).getByRole('button', { name: 'Accommodations', exact: true }).click()
  await expect(page.getByText('No verified accommodations are currently available.')).toBeVisible()
  await page.getByRole('textbox', { name: 'Search by city...' }).fill('Unknown Place')
  await expect(page.getByText('No accommodations found for this location.')).toBeVisible()
})

test('submits SOS and keeps caller details private until a verified NGO claims it', async ({ page }) => {
  const ngo = await register(page, 'Partner Hub', 'NGO')
  await signOut(page, ngo.name)
  await approvePartner(page, ngo.name)
  await signOut(page, 'Administrator')
  await signIn(page, 'Partner Hub', 'NGO', ngo.email, 'Resource Provider Dashboard')
  await page.getByRole('button', { name: 'SOS Queue', exact: true }).click()
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await page.getByRole('button', { name: 'Find Help', exact: true }).click()
  await page.context().grantPermissions(['geolocation'], { origin: new URL(page.url()).origin })
  await page.context().setGeolocation({ latitude: 37.7749, longitude: -122.4194 })
  let sosPayload: { location?: string } | undefined
  await page.route('**/*', async route => {
    if (new URL(route.request().url()).pathname !== '/api/sos') {
      await route.continue()
      return
    }
    sosPayload = route.request().postDataJSON() as { location?: string }
    await route.continue()
  })
  await page.getByRole('button', { name: 'Emergency SOS', exact: true }).click()
  await expect(page.locator('.sos-feedback')).toContainText('SOS request submitted to WarBridge')
  expect(sosPayload?.location).toBe('Coordinates: 37.774900, -122.419400')
  await expect(page.getByRole('button', { name: 'SOS submitted', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: 'Open your portal', exact: true }).click()
  await page.getByRole('button', { name: 'SOS Queue', exact: true }).click()
  const visibleSos = page.locator('.request-modal-row').filter({ hasText: 'Emergency request' })
  await expect(visibleSos).toBeVisible()
  await visibleSos.getByRole('button', { name: 'View / claim', exact: true }).click()
  const detail = page.getByRole('dialog')
  await expect(detail).toContainText('Caller details are private')
  await expect(detail).not.toContainText('37.774900')
  await detail.getByRole('button', { name: 'Claim SOS', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  await page.getByRole('button', { name: 'SOS Queue', exact: true }).click()
  await page.locator('.request-modal-row').getByRole('button', { name: 'View details', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText('37.774900, -122.419400')
})

test('submits SOS when location permission is denied', async ({ page }) => {
  await page.evaluate(() => {
    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: {
        getCurrentPosition(_success: PositionCallback, error: PositionErrorCallback) {
          error({ code: 1, message: 'Permission denied', PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 })
        },
      },
    })
  })

  let submittedBody: { location?: string } | undefined
  await page.route('**/*', async route => {
    if (new URL(route.request().url()).pathname !== '/api/sos') {
      await route.continue()
      return
    }
    submittedBody = route.request().postDataJSON() as { location?: string }
    await route.continue()
  })

  const sosButton = page.locator('.sos-button')
  await sosButton.click()
  await expect(page.locator('.sos-feedback')).toContainText('Your location was unavailable')
  expect(submittedBody?.location).toBe('Location unavailable.')
})

test('shows SOS failures and prevents duplicate sends while processing', async ({ page }) => {
  let requestCount = 0
  let releaseResponse = () => {}
  const responseGate = new Promise<void>(resolve => {
    releaseResponse = resolve
  })
  await page.route('**/*', async route => {
    if (new URL(route.request().url()).pathname !== '/api/sos') {
      await route.continue()
      return
    }
    requestCount += 1
    await responseGate
    await route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ error: 'Temporary SOS test failure' }),
    })
  })

  const sosButton = page.locator('.sos-button')
  await sosButton.click()
  await expect(sosButton).toBeDisabled()
  await expect(sosButton).toHaveAttribute('aria-busy', 'true')
  try {
    await sosButton.dispatchEvent('click')
    expect(requestCount).toBe(1)
  } finally {
    releaseResponse()
  }

  await expect(page.locator('.sos-feedback-error')).toContainText('Temporary SOS test failure')
  await expect(sosButton).toBeEnabled()
  expect(requestCount).toBe(1)
})

test('publishes a partner alert and displays it publicly', async ({ page }) => {
  const ngo = await register(page, 'Partner Hub', 'NGO')
  await signOut(page, ngo.name)
  await approvePartner(page, ngo.name)
  await signOut(page, 'Administrator')
  await signIn(page, 'Partner Hub', 'NGO', ngo.email, 'Resource Provider Dashboard')
  const title = `E2E food alert ${Date.now()}`
  await page.getByLabel('Title', { exact: true }).fill(title)
  await page.getByLabel('Message', { exact: true }).fill('Community meals are available today.')
  await page.getByRole('button', { name: 'Post alert', exact: true }).click()
  await expect(page.locator('.toast[role="status"]')).toContainText('Community alert posted')
  await page.getByRole('button', { name: 'Find Help', exact: true }).click()
  await page.getByRole('button', { name: 'Alerts', exact: true }).click()
  await expect(page.getByRole('heading', { name: title })).toBeVisible()
})

test('supports keyboard focus, accessible dialog states, labels, and reduced motion', async ({ page }) => {
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Sign in to WarBridge' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toHaveAttribute('aria-modal', 'true')
  await expect(dialog).toBeFocused()

  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Close dialog' })).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(page.getByRole('button', { name: 'Continue as a civilian' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Close dialog' })).toBeFocused()

  await page.getByRole('tab', { name: 'Administrator' }).click()
  await page.getByLabel('Administrator username or email').fill('missing-admin@example.test')
  await page.getByLabel('Password', { exact: true }).fill('incorrect-password')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Invalid name or password')
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(page.getByRole('button', { name: 'Sign In', exact: true })).toBeFocused()

  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  const animationDuration = await page.locator('.modal-backdrop').evaluate(element => getComputedStyle(element).animationDuration)
  expect(animationDuration.split(',').every(duration => parseFloat(duration) <= 0.01)).toBe(true)
})

test('keeps the public and modal interfaces accessible with adequate contrast', async ({ page }) => {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  expect(results.violations).toEqual([])

  await page.getByRole('button', { name: 'Find Shelters', exact: true }).click()
  const modalResults = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  expect(modalResults.violations).toEqual([])
})

test('fits mobile layouts and applies Arabic RTL when switching language', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  const mobileWidth = await page.evaluate(() => ({
    document: document.documentElement.scrollWidth,
    viewport: document.documentElement.clientWidth,
  }))
  expect(mobileWidth.document).toBeLessThanOrEqual(mobileWidth.viewport)

  await page.getByRole('combobox', { name: 'Language' }).selectOption('ar')
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar')
  const rtlWidth = await page.evaluate(() => ({
    document: document.documentElement.scrollWidth,
    viewport: document.documentElement.clientWidth,
  }))
  expect(rtlWidth.document).toBeLessThanOrEqual(rtlWidth.viewport)
  const rtlResults = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  expect(rtlResults.violations).toEqual([])
})