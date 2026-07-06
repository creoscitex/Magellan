import xml.etree.ElementTree as ET
from pathlib import Path

def remove_empty_tags_from_osm(input_path: Path, output_path: Path) -> None:
    """
    Remove all <tag ... v=""/> and <tag ... v=" "/> from an OSM XML file.
    Writes cleaned XML to output_path. If input_path == output_path, uses a temporary file for safe replacement.
    Streaming implementation: low memory, fast for big files.
    """
    import tempfile, shutil
    import xml.etree.ElementTree as ET
    inplace = input_path.resolve() == output_path.resolve()
    temp_output = None
    if inplace:
        temp = tempfile.NamedTemporaryFile(delete=False, suffix=output_path.suffix)
        temp_output = Path(temp.name)
        temp.close()
        real_output = temp_output
    else:
        real_output = output_path

    context = ET.iterparse(str(input_path), events=("start", "end"))
    _, root = next(context)  # get root element
    with open(real_output, "wb") as f:
        # Write XML declaration and root start tag
        f.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        root_attrib = ' '.join(f'{k}="{v}"' for k, v in root.attrib.items())
        f.write(f'<{root.tag} {root_attrib}>\n'.encode("utf-8"))

        for event, elem in context:
            if event == "end" and elem.tag in ("node", "way", "relation"):
                # Remove empty tags
                for tag in list(elem.findall("tag")):
                    v = tag.get("v")
                    if v is None or v.strip() == "":
                        elem.remove(tag)
                # Write cleaned element
                f.write(ET.tostring(elem, encoding="utf-8"))
                f.write(b"\n")
                root.clear()  # free memory

        # Write root end tag
        f.write(f'</{root.tag}>\n'.encode("utf-8"))

    if inplace:
        shutil.move(str(temp_output), str(output_path))

if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3:
        print("Usage: python remove_empty_tags.py input.osm output.osm")
        sys.exit(1)
    remove_empty_tags_from_osm(Path(sys.argv[1]), Path(sys.argv[2]))
