import { getCmsRequestUser, toUserDto } from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const user = await getCmsRequestUser(event)
    return {
      user: user ? toUserDto(user) : null,
    }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
