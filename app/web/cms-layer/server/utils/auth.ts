import type { H3Event } from 'h3'
import type { CmsUserDto } from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type { CmsUserRecord } from '../db/schema'
import { Buffer } from 'node:buffer'
import { createHash, randomBytes, scrypt, timingSafeEqual } from 'node:crypto'
import { promisify } from 'node:util'
import { eq } from 'drizzle-orm'
import { getCmsDb } from '../db'
import { sessions, users } from '../db/schema'
import { getCmsSessionTtlDays } from './config'
import { CmsServiceError } from './errors'

const scryptAsync = promisify(scrypt)

export const CMS_SESSION_COOKIE = 'rcc4all_cms_session'
const SCRYPT_KEY_LENGTH = 64
const HASH_PREFIX = 'scrypt'
const DUMMY_PASSWORD_HASH = `${HASH_PREFIX}$${'00'.repeat(16)}$${'00'.repeat(SCRYPT_KEY_LENGTH)}`

export function normalizeEmail(email: string): string {
  return email.trim().toLowerCase()
}

export async function hashPassword(password: string): Promise<string> {
  const salt = randomBytes(16).toString('hex')
  const derived = (await scryptAsync(password, salt, SCRYPT_KEY_LENGTH)) as Buffer
  return `${HASH_PREFIX}$${salt}$${derived.toString('hex')}`
}

export async function verifyPassword(password: string, storedHash: string): Promise<boolean> {
  const parts = storedHash.split('$')
  if (parts.length !== 3 || parts[0] !== HASH_PREFIX)
    return false

  const [, salt, expectedHex] = parts
  if (!salt || !expectedHex || expectedHex.length !== SCRYPT_KEY_LENGTH * 2)
    return false

  const expected = Buffer.from(expectedHex, 'hex')
  if (expected.length !== SCRYPT_KEY_LENGTH)
    return false

  const actual = (await scryptAsync(password, salt, SCRYPT_KEY_LENGTH)) as Buffer
  if (actual.length !== expected.length)
    return false

  return timingSafeEqual(actual, expected)
}

export function hashSessionToken(token: string): string {
  return createHash('sha256').update(token).digest('hex')
}

export function toUserDto(user: CmsUserRecord): CmsUserDto {
  return {
    id: user.id,
    email: user.email,
    name: user.name,
    roles: [...user.roles],
    createdAt: user.createdAt,
    updatedAt: user.updatedAt,
  }
}

export async function createSession(
  db: CmsDb,
  userId: number,
  ttlDays = getCmsSessionTtlDays(),
): Promise<{ token: string, expiresAt: Date }> {
  const token = randomBytes(32).toString('base64url')
  const id = hashSessionToken(token)
  const now = new Date()
  const expiresAt = new Date(now.getTime() + ttlDays * 24 * 60 * 60 * 1000)

  await db.insert(sessions).values({
    id,
    userId,
    expiresAt: expiresAt.toISOString(),
    createdAt: now.toISOString(),
  })

  return { token, expiresAt }
}

export async function getSessionUser(
  db: CmsDb,
  rawToken: string | null | undefined,
): Promise<CmsUserRecord | null> {
  if (!rawToken)
    return null

  const sessionId = hashSessionToken(rawToken)
  const rows = await db
    .select({
      sessionId: sessions.id,
      expiresAt: sessions.expiresAt,
      user: users,
    })
    .from(sessions)
    .innerJoin(users, eq(sessions.userId, users.id))
    .where(eq(sessions.id, sessionId))
    .limit(1)

  const match = rows[0]
  if (!match)
    return null

  if (Date.parse(match.expiresAt) <= Date.now()) {
    await db.delete(sessions).where(eq(sessions.id, sessionId))
    return null
  }

  return match.user
}

export async function revokeSession(
  db: CmsDb,
  rawToken: string | null | undefined,
): Promise<void> {
  if (!rawToken)
    return
  await db.delete(sessions).where(eq(sessions.id, hashSessionToken(rawToken)))
}

export async function revokeUserSessions(db: CmsDb, userId: number): Promise<void> {
  await db.delete(sessions).where(eq(sessions.userId, userId))
}

export async function authenticateCredentials(
  db: CmsDb,
  email: string,
  password: string,
): Promise<CmsUserRecord | null> {
  const normalized = normalizeEmail(email)
  const found = await db
    .select()
    .from(users)
    .where(eq(users.email, normalized))
    .limit(1)

  const user = found[0]
  if (!user) {
    await verifyPassword(password, DUMMY_PASSWORD_HASH)
    return null
  }

  const valid = await verifyPassword(password, user.passwordHash)
  return valid ? user : null
}

export function setCmsSessionCookie(event: H3Event, token: string, expiresAt: Date): void {
  setCookie(event, CMS_SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: 'lax',
    secure: !import.meta.dev,
    path: '/',
    expires: expiresAt,
  })
}

export function clearCmsSessionCookie(event: H3Event): void {
  deleteCookie(event, CMS_SESSION_COOKIE, {
    httpOnly: true,
    sameSite: 'lax',
    secure: !import.meta.dev,
    path: '/',
  })
}

export async function getCmsRequestUser(event: H3Event, db?: CmsDb): Promise<CmsUserRecord | null> {
  const token = getCookie(event, CMS_SESSION_COOKIE)
  if (!token)
    return null
  const database = db ?? await getCmsDb()
  return await getSessionUser(database, token)
}

export async function requireCmsRequestUser(event: H3Event, db?: CmsDb): Promise<CmsUserRecord> {
  const user = await getCmsRequestUser(event, db)
  if (!user) {
    throw new CmsServiceError(401, 'Authentication required')
  }
  return user
}
