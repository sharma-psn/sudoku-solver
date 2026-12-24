import { Controller, Get } from '@nestjs/common';
import { AppService } from './app.service';
import { PythonService } from './python-ocr/python.service';

@Controller()
export class AppController {
  [x: string]: any;
  constructor(
    private readonly appService: AppService,
    private readonly pythonService: PythonService,
  ) {}

  @Get()
  sudokuApp(): string {
    return this.appService.sudokuApp();
  }

  @Get('health')
  async health() {
    const pythonHealth: unknown = await this.pythonService.checkHealth();
    if (
      typeof pythonHealth !== 'object' ||
      pythonHealth === null ||
      !('status' in pythonHealth) ||
      pythonHealth.status !== 'ok'
    ) {
      return {
        status: 'error',
        message: 'Python service is unavailable',
      };
    }
    return {
      status: 'ok',
      service: 'NestJS Backend',
      timestamp: new Date().toISOString(),
    };
  }
}
