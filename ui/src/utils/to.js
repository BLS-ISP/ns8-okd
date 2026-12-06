/**
 * Wraps a Promise into a [err, data] tuple for concise async/await error handling.
 * @param {Promise<any>} promise
 * @returns {Promise<[Error|null, any]>}
 */
export default function to(promise) {
  return promise
    .then((data) => [null, data])
    .catch((err) => [err, undefined]);
}
