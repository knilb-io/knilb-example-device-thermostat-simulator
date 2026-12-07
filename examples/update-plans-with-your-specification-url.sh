#!/bin/sh
# Point the four exported plans at your copy of the specification in Knilb.
#
#   examples/update-plans-with-your-specification-url.sh <specification URL> [folder]
#
# Copy the URL from the specification's page in Knilb, with the copy button on its
# URL line. The folder is the one `thermostat-simulator export -o` wrote, knilb-files
# by default. Run the script again to change the URL.
set -eu

usage() {
  echo "Usage: $0 <specification URL> [folder]"
  echo "The folder is the one \`thermostat-simulator export -o\` wrote: knilb-files by default."
}

case ${1:-} in
  -h | --help)
    usage
    exit 0
    ;;
esac
if [ $# -lt 1 ] || [ $# -gt 2 ]; then
  usage >&2
  exit 2
fi

# Without any query, fragment or last slash.
url=${1%%[?#]*}
url=${url%/}
folder=${2:-knilb-files}

# Only letters, digits and . : / - pass, so the URL is safe in the sed command below.
if ! printf '%s\n' "$url" |
  grep -Eqx 'https?://[A-Za-z0-9.-]+(:[0-9]+)?/specs/[0-9A-Fa-f-]{36}' ||
  [ "$(printf '%s\n' "$url" | wc -l)" -ne 1 ]; then
  {
    echo "This is not the URL of a specification in Knilb: $1"
    echo "It looks like https://app.knilb.com/specs/ and a long ID. Copy it with the copy"
    echo "button on the URL line of the specification's page. Nothing was changed."
  } >&2
  exit 1
fi

plan_file() {
  echo "$folder/arazzo/knilb-plan-$1.arazzo.yaml"
}
plans='temperature-check temperature-soak setpoint-hold setpoint-sweep'

# Check all four before changing any.
for plan in $plans; do
  file=$(plan_file "$plan")
  if [ ! -f "$file" ]; then
    {
      echo "Can't find $file. Write the files first:"
      echo "  thermostat-simulator export -o $folder"
      echo "Nothing was changed."
    } >&2
    exit 1
  fi
  if [ "$(grep -c '^    url: ' "$file")" -ne 1 ]; then
    echo "Can't find the one url line in $file. Nothing was changed." >&2
    exit 1
  fi
done

echo "Set the specification's URL in the four plans:"
for plan in $plans; do
  file=$(plan_file "$plan")
  changed=$(sed "s|^    url: .*|    url: $url|" "$file")
  printf '%s\n' "$changed" >"$file"
  echo "  $file"
done
echo "Next, create a plan from each file in Knilb: Plans, New Plan, From an Arazzo file."
