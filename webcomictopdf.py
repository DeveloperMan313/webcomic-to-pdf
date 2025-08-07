import argparse
from datetime import datetime, timezone
import glob
import os
import shutil
import time
import urllib.parse
from fpdf import FPDF
import lxml.html
from PIL import Image, UnidentifiedImageError
import requests


ACCEPT_ENCODING = 'gzip, deflate, br, zstd'
USER_AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/13.1.2 Safari/605.1.15'


def resize_image_to_fit_width(image: Image, max_width: int) -> Image:
    img_width, img_height = image.size
    if img_width > max_width:
        scale = max_width / img_width
        new_width = int(img_width * scale)
        new_height = int(img_height * scale)
        resized_image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
        return resized_image
    return image


def convert_to_pdf(name: str) -> None:
    pdf = FPDF('P', 'mm', 'A4')
    pdf.set_auto_page_break(auto=False)

    page_width_mm, page_height_mm = 210, 297
    page_width_px = int(page_width_mm * 96 / 25.4)
    page_height_px = int(page_height_mm * 96 / 25.4)

    print(f'PDF page size: {page_width_px}x{page_height_px} pixels')

    tmp_path = os.path.join(name, 'tmp')
    if not os.path.exists(tmp_path):
        os.makedirs(tmp_path)

    imgs = sorted(
        glob.glob(os.path.join(name, '*.jpg')), key=lambda s: int(s[len(name) + 1 : -4])
    )

    for img_path in imgs:
        try:
            cover = Image.open(img_path)
            # First, resize the image to fit within the page width
            cover = resize_image_to_fit_width(cover, page_width_px)
            img_width, img_height = cover.size

            print(f'\nProcessing Image: {img_path}')
            print(f'Raw Image size: {img_width}x{img_height} pixels')

            # Continue with the aspect ratio check and segmentation as before...
            pdf_aspect_ratio = page_width_px / page_height_px
            img_aspect_ratio = img_width / img_height

            print(f'PDF Aspect Ratio: {pdf_aspect_ratio:.2f}')
            print(f'Image Aspect Ratio: {img_aspect_ratio:.2f}')

            ratio_difference = (
                abs(img_aspect_ratio - pdf_aspect_ratio) / pdf_aspect_ratio
            )
            print(f'Aspect Ratio Difference: {ratio_difference * 100:.2f}%')

            if ratio_difference > 0.15:
                print(
                    f'--> Image ratio difference is {ratio_difference * 100:.2f}%, processing as a lengthy image.'
                )

                current_top = 0
                while current_top < img_height:
                    crop_bottom = min(current_top + page_height_px, img_height)
                    new_image_part = cover.crop(
                        (0, current_top, img_width, crop_bottom)
                    )
                    current_top = crop_bottom

                    img_part_width, img_part_height = new_image_part.size

                    temp_img_path = os.path.join(
                        os.getcwd(),
                        name,
                        'tmp',
                        f'cropped_{img_path[len(name) + 1:-4]}_{current_top}.jpg',
                    )
                    new_image_part.save(temp_img_path)

                    img_width_mm = img_part_width * 25.4 / 96
                    img_height_mm = img_part_height * 25.4 / 96

                    print(
                        f'Adding lengthy image segment with size: {img_part_width}x{img_part_height} pixels'
                    )

                    pdf.add_page()
                    pdf.set_fill_color(0, 0, 0)  # Black background
                    pdf.rect(
                        0, 0, page_width_mm, page_height_mm, 'F'
                    )  # Fill the entire page

                    pdf.image(temp_img_path, 0, 0, img_width_mm, img_height_mm)

            else:
                print(
                    f'--> Image ratio difference is {ratio_difference * 100:.2f}%, processing as a normal image.'
                )

                img_width_mm = img_width * 25.4 / 96
                img_height_mm = img_height * 25.4 / 96

                scale = min(
                    page_width_mm / img_width_mm, page_height_mm / img_height_mm
                )
                new_width = img_width_mm * scale
                new_height = img_height_mm * scale

                print(
                    f'Adding normal image with scaled size: {new_width:.2f}mm x {new_height:.2f}mm'
                )

                # For normal images, each image starts on a new page
                pdf.add_page()
                pdf.set_fill_color(0, 0, 0)  # Black background
                pdf.rect(
                    0, 0, page_width_mm, page_height_mm, 'F'
                )  # Fill the entire page

                x_offset = (page_width_mm - new_width) / 2
                y_offset = (page_height_mm - new_height) / 2

                pdf.image(img_path, x_offset, y_offset, new_width, new_height)

            cover.close()  # Ensure the image file is closed before trying to delete it
        except UnidentifiedImageError as e:
            print(f'Error processing image {img_path}: {e}')
            continue  # Skip the problematic image

    shutil.rmtree(os.path.join(name, 'tmp'))

    try:
        pdf.output(f'{name}.pdf', 'F')
        print(f'Downloaded {name} successfully')
    except FileNotFoundError as e:
        print(f'Failed to save PDF: {e}')


def download_image(fname: str, url: str) -> None:
    retry_attempts = 5
    for attempt in range(retry_attempts):
        try:
            domain = urllib.parse.urlparse(url).netloc
            headers = {
                'Accept': 'image/png,image/svg+xml,image/*;q=0.8,video/*;q=0.8,*/*;q=0.5',
                'Accept-Encoding': ACCEPT_ENCODING,
                'User-Agent': USER_AGENT,
                'Host': domain,
                'Connection': 'keep-alive',
            }
            response = requests.get(url, headers=headers, stream=True)

            if response.status_code != 200:
                raise Exception(f'HTTP error: {response.status_code}')

            content_type = response.headers.get('Content-Type')
            if not content_type or 'image' not in content_type:
                raise Exception(f'Invalid content type: {content_type}')

            # Save the response content to a file
            with open(fname, 'wb') as f:
                f.write(response.content)

            # Verify if the image is valid
            with Image.open(fname) as img:
                img.verify()

            inputimage = Image.open(fname).convert('RGBA')
            image = Image.new('RGB', inputimage.size, 'WHITE')
            image.paste(inputimage, (0, 0), inputimage)
            image.save(fname)
            break  # Break the loop if download is successful
        except (
            requests.exceptions.RequestException,
            UnidentifiedImageError,
            Exception,
        ) as e:
            print(f'Error downloading image {fname} from {url}: {e}')
            if os.path.exists(fname):
                os.remove(fname)
            if attempt < retry_attempts - 1:
                time.sleep(2**attempt)
            else:
                # Save error response for analysis
                error_filename = f'error_{fname}.html'
                with open(error_filename, 'wb') as f:
                    f.write(response.content)
                print(f'Saved error response content to {error_filename}')


def download_comic(
    start_url: str,
    image_xpath: str,
    link_next_xpath: str,
    count: int,
    name: str,
    start_idx: int,
) -> None:
    headers = {
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Encoding': ACCEPT_ENCODING,
        'User-Agent': USER_AGENT,
        'Connection': 'keep-alive',
    }
    current_url = start_url

    if not os.path.exists(name):
        os.makedirs(name)

    for i in range(start_idx, start_idx + count):
        response = requests.get(current_url, headers=headers, stream=True)
        if response.status_code != 200:
            raise Exception(f'HTTP error: {response.status_code}')

        response.raw.decode_content = True
        tree = lxml.html.parse(response.raw)

        # Get URL and download image
        img_nodes = tree.xpath(image_xpath)
        if not img_nodes:
            raise Exception(f'image_xpath at URL {current_url} points to nothing')

        img_node = img_nodes[0]
        if img_node.tag != 'img':
            raise Exception(
                f'image_xpath at URL {current_url} points to tag of type {img_node.tag} (must be img)'
            )

        img_src = img_node.get('src')
        if not img_src:
            raise Exception(f'img tag at URL {current_url} does not have src attribute')

        download_image(os.path.join(name, f'{i}.jpg'), img_src)

        # Get URL and update current_url
        a_nodes = tree.xpath(link_next_xpath)
        if not a_nodes:
            raise Exception(f'link_next_xpath at URL {current_url} points to nothing')

        a_node = a_nodes[0]
        if a_node.tag != 'a':
            raise Exception(
                f'link_next_xpath at URL {current_url} points to tag of type {img_node.tag} (must be a)'
            )

        a_href = a_node.get('href')
        if not a_href:
            raise Exception(f'a tag at URL {current_url} does not have href attribute')

        current_url = a_href

        print(f'Downloaded chapter idx {i} at URL {current_url}')

        time.sleep(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog='Webcomic to PDF',
        description='Downloads webcomics and converts them into PDF files',
    )
    parser.add_argument('start_url')
    parser.add_argument('image_xpath')
    parser.add_argument('link_next_xpath')
    parser.add_argument('-c', '--count', type=int, default=1_000_000)
    parser.add_argument(
        '-n',
        '--name',
        default=datetime.now(timezone.utc).strftime('%d-%m-%yT%H-%M-%S-%fZ'),
    )
    parser.add_argument('-i', '--start_idx', type=int, default=0)

    args = parser.parse_args()
    download_comic(
        args.start_url,
        args.image_xpath,
        args.link_next_xpath,
        args.count,
        args.name,
        args.start_idx,
    )
    convert_to_pdf(args.name)


if __name__ == '__main__':
    main()
