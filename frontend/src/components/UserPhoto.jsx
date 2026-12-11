import { usePhoto } from '../services/photos'

// the signed-in person's photo in a round slot; their initials (children) when there is none
export default function UserPhoto({ user, className = '', children }) {
  const url = usePhoto(user?.id, user?.photo)
  if (url) return <img src={url} alt="" aria-hidden="true" className={`${className} object-cover`} data-testid="user-photo" />
  return <div className={className}>{children}</div>
}
